from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
import zipfile
from datetime import UTC, datetime, timedelta
from functools import cached_property
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ecom_crawler.runtime.models import (
    BuildRecord,
    BuildTarget,
    QualityFeedback,
    RuleVersion,
    SiteRule,
    Task,
    WorkbenchNode,
    WorkbenchTaskDef,
    WorkItem,
    utc_now,
)
from ecom_crawler.runtime.rule import load_rule
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.runtime.target import site_identity
from ecom_crawler.runtime.worker import Worker
from ecom_crawler.web.app import (
    _reconcile_trash,
    create_app,
)
from ecom_crawler.web.task_views import (
    _cached_task_result,
    _load_result,
    _workbench_run_can_continue,
)
from tests.ledger_fixture import keep_test_wal_open, prepare_empty_ledger
from tests.test_execution import RULE_TEMPLATE, fixture_server

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


class FakeBuildManager:
    max_concurrent = 1

    def __init__(self, store: TaskStore) -> None:
        self.store = store

    def onboarding_budget(self) -> tuple[dict[str, int], bool]:
        return (
            {
                "max_seconds": 60,
                "max_input_tokens": 1000,
                "max_output_tokens": 1000,
            },
            False,
        )

    def start(self, target: BuildTarget, **kwargs) -> BuildRecord:
        request = {
            "auto_collect": bool(kwargs.get("auto_collect")),
            "build_assist": bool(kwargs.get("build_assist")),
            "workbench_node_id": kwargs.get("workbench_node_id"),
            "origin_task_id": kwargs.get("origin_task_id"),
            "target": {
                "name": target.name,
                "input_url": target.input_url,
                "site_key": target.site_key,
                "domain": target.domain,
                "market": target.market,
                "language": target.language,
            },
        }
        build = BuildRecord(
            build_id=f"build-{target.site_key.replace('.', '-')}",
            site_key=target.site_key,
            origin_task_id=kwargs.get("origin_task_id"),
            state="QUEUED",
            request=request,
        )
        self.store.create_build(build)
        return build


class WorkbenchStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.store = TaskStore(self.root / "tasks.db")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_create_nodes_and_dismiss_runs_are_incremental(self) -> None:
        group = self.store.create_workbench_group(
            WorkbenchNode(node_id="g-1", node_type="group", name="法国")
        )
        self.assertEqual(group.node_id, "g-1")
        self.assertEqual(self.store.list_workbench_nodes()[0].name, "法国")
        self.assertIsNone(self.store.get_workbench_node("missing"))
        self.assertEqual(self.store.list_workbench_dismissals(), set())
        self.store.dismiss_workbench_runs(["task-1"])
        self.assertEqual(self.store.list_workbench_dismissals(), {"task-1"})
        self.store.restore_workbench_runs(["task-1"])
        self.assertEqual(self.store.list_workbench_dismissals(), set())

    def test_site_identity_normalizes_domain_entry_and_market(self) -> None:
        self.assertEqual(
            site_identity(
                "www.Fixture.example",
                "https://www.fixture.example/",
                "gb",
            ),
            ("fixture.example", None, "GB"),
        )
        self.assertEqual(
            site_identity(
                "fixture.example",
                "https://fixture.example/list?p=2",
                "fr",
            ),
            ("fixture.example", "https://fixture.example/list?p=2", "FR"),
        )

    def test_feedback_summaries_latest_and_open_counts(self) -> None:
        self.store.create_feedback(
            QualityFeedback(
                feedback_id="fb-1",
                request_id="req-1",
                task_id="task-1",
                category="OTHER",
                expectation="first",
                created_at="2026-01-01T00:00:00Z",
            )
        )
        self.store.create_feedback(
            QualityFeedback(
                feedback_id="fb-2",
                request_id="req-2",
                task_id="task-1",
                category="OTHER",
                expectation="resolved",
                status="RESOLVED",
                created_at="2026-01-02T00:00:00Z",
            )
        )
        self.store.create_feedback(
            QualityFeedback(
                feedback_id="fb-3",
                request_id="req-3",
                task_id="task-2",
                category="OTHER",
                expectation="wontfix",
                status="WONTFIX",
                created_at="2026-01-03T00:00:00Z",
            )
        )

        summaries = self.store.feedback_summaries(["task-1", "task-2", "task-3"])

        self.assertEqual(
            summaries["task-1"],
            {"open": 1, "latest_id": "fb-2", "latest_status": "RESOLVED"},
        )
        self.assertEqual(
            summaries["task-2"],
            {"open": 0, "latest_id": "fb-3", "latest_status": "WONTFIX"},
        )
        self.assertNotIn("task-3", summaries)
        self.assertEqual(self.store.feedback_summaries([]), {})

    def test_create_task_idempotent_links_run_to_workbench_task(self) -> None:
        now = utc_now()
        self.store.create_workbench_task(
            WorkbenchNode(
                node_id="n-owned",
                node_type="task",
                name="owned task",
                created_at=now,
                updated_at=now,
            ),
            WorkbenchTaskDef(
                node_id="n-owned",
                input_url="https://fixture.example/",
                domain="fixture.example",
                site_key="fixture.example",
                rule_id="fixture-local",
                rule_version="2026.11.21-1",
                rule_path="fixture.yaml",
                created_at=now,
                updated_at=now,
            ),
        )
        task = Task(
            task_id="web-owned",
            plan_id="fixture-local",
            plan_version="2026.11.21-1",
            task_type="product",
            state="QUEUED",
            site_key="fixture.example",
        )
        created_task, created = self.store.create_task_idempotent(
            task,
            "owned-request",
            "{}",
            node_id="n-owned",
        )
        self.assertTrue(created)
        self.assertEqual(created_task.task_id, "web-owned")
        mapped = self.store.get_workbench_run("web-owned")
        self.assertIsNotNone(mapped)
        self.assertEqual(mapped.node_id, "n-owned")

        replay, created_again = self.store.create_task_idempotent(
            task,
            "owned-request",
            "{}",
            node_id="n-owned",
        )
        self.assertFalse(created_again)
        self.assertEqual(replay.task_id, "web-owned")
        self.assertEqual(self.store.get_workbench_run("web-owned").node_id, "n-owned")


class WorkbenchApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.out_root = self.root / "out"
        self.out_root.mkdir()
        self.rules_dir = self.root / "rules"
        self.rules_dir.mkdir()
        (self.rules_dir / "fixture.yaml").write_text(
            RULE_TEMPLATE.replace("__BASE__", "https://fixture.example"),
            encoding="utf-8",
        )

    @cached_property
    def app(self) -> FastAPI:
        prepare_empty_ledger(self.db_path)
        app = create_app(self.db_path, self.out_root, self.rules_dir)
        keep_test_wal_open(self, app.state.store)
        return app

    @cached_property
    def client(self) -> TestClient:
        return TestClient(self.app, headers=CLIENT_HEADERS)

    @property
    def store(self) -> TaskStore:
        return self.app.state.store

    def create_task_node(
        self,
        *,
        input_url: str = "https://fixture.example/",
        proxy: str | None = None,
        attach_rule: bool = True,
        browser_assist: bool = False,
    ) -> tuple[str, str]:
        group = self.client.post(
            "/api/workbench/groups",
            json={"name": "独立任务"},
        )
        self.assertEqual(group.status_code, 201, group.text)
        group_id = group.json()["node"]["node_id"]
        created = self.client.post(
            "/api/workbench/tasks",
            json={
                "name": "fixture.example",
                "input_url": input_url,
                "parent_id": group_id,
                "task_type": "product",
                "collection_mode": "formal",
                "browser_assist": browser_assist,
                "country": "GB",
                "language": "en-GB",
                "market": "GB",
                "category": "toy",
                "proxy": proxy,
                "limits": {
                    "max_urls": 10,
                    "max_products": 3,
                    "max_seconds": 60,
                    "max_attempts": 1,
                },
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        node_id = created.json()["node"]["node_id"]
        if attach_rule:
            self.attach_fixture_rule(node_id)
        return group_id, node_id

    def attach_fixture_rule(
        self,
        node_id: str,
        *,
        version: str = "2026.11.21-1",
        status: str = "active",
        activate: bool = True,
        source_build_id: str | None = None,
        parent_version: str | None = None,
        rule_text: str | None = None,
    ) -> str:
        definition = self.store.get_workbench_task_def(node_id)
        self.assertIsNotNone(definition)
        assert definition is not None
        target_dir = self.rules_dir / "tasks" / node_id
        target_dir.mkdir(parents=True, exist_ok=True)
        template = rule_text or (self.rules_dir / "fixture.yaml").read_text(
            encoding="utf-8"
        )
        content = template.replace(
            'rule_id: "fixture-local"',
            f'rule_id: "{definition.rule_id}"',
        ).replace(
            'rule_version: "2026.11.21-1"',
            f'rule_version: "{version}"',
        )
        target = target_dir / f"{version}.yaml"
        target.write_text(content, encoding="utf-8")
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        self.store.create_rule_version(
            RuleVersion(
                rule_id=definition.rule_id,
                rule_version=version,
                sha256=digest,
                path=target.relative_to(self.rules_dir).as_posix(),
                status=status,
                parent_version=parent_version,
                source_build_id=source_build_id,
                activated_at=utc_now() if status == "active" else None,
                activated_by="test" if status == "active" else None,
            )
        )
        if activate:
            self.store.update_workbench_task(
                node_id,
                utc_now(),
                rule_version=version,
                rule_path=target.relative_to(self.rules_dir).as_posix(),
            )
        return target.relative_to(self.rules_dir).as_posix()

    def attach_passed_candidate(
        self,
        node_id: str,
        *,
        version: str,
        build_id: str,
        parent_version: str | None = None,
        feedback_id: str | None = None,
        feedback_ids: list[str] | None = None,
        request: dict[str, object] | None = None,
        validation: dict[str, object] | None = None,
    ) -> RuleVersion:
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        self.attach_fixture_rule(
            node_id,
            version=version,
            status="candidate",
            activate=False,
            source_build_id=build_id,
            parent_version=parent_version,
        )
        target = self.store.get_rule_version(definition.rule_id, version)
        assert target is not None
        evidence = "e" * 64
        validation_payload = validation or {
            "status": "PASSED",
            "candidate_smoke": {
                "executed": True,
                "valid_products": 1,
                "failed_products": 0,
            },
            "regression": {
                "required": False,
                "executed": False,
                "checked": 0,
                "regressions": [],
            },
        }
        validation_payload = dict(validation_payload)
        validation_payload.setdefault("evidence_sha256", evidence)
        evidence = str(validation_payload["evidence_sha256"])
        self.store.create_build(
            BuildRecord(
                build_id=build_id,
                site_key=definition.site_key,
                origin_task_id=node_id,
                state="FINISHED",
                outcome="succeeded",
                rule_id=definition.rule_id,
                rule_version=version,
                target_rule_version=version,
                target_rule_sha256=target.sha256,
                evidence_sha256=evidence,
                request=dict(request or {}),
                feedback_id=feedback_id,
                feedback_ids=list(feedback_ids or []),
                validation=validation_payload,
            )
        )
        return target

    def create_group(self, name: str, *, parent_id: str | None = None) -> str:
        payload: dict[str, object] = {"name": name}
        if parent_id is not None:
            payload["parent_id"] = parent_id
        group = self.client.post("/api/workbench/groups", json=payload)
        self.assertEqual(group.status_code, 201, group.text)
        return group.json()["node"]["node_id"]

    def clone_task_node(
        self, node_id: str, *, parent_id: str, name: str
    ) -> str:
        cloned = self.client.post(
            f"/api/workbench/tasks/{node_id}/clone",
            json={"name": name, "parent_id": parent_id, "copy_rule": True},
        )
        self.assertEqual(cloned.status_code, 201, cloned.text)
        return cloned.json()["node"]["node_id"]

    def start_finished_run(self, node_id: str, *, files: bool = True) -> str:
        started = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={
                "acknowledge_stale": True,
                "acknowledge_unlimited": True,
            },
        )
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        if files:
            self.write_cleanup_files(task_id)
        return task_id

    def create_group_tree(self) -> tuple[str, list[str]]:
        group_id, node_id = self.create_task_node()
        nested_id = self.create_group("嵌套目录", parent_id=group_id)
        cloned_id = self.clone_task_node(
            node_id, parent_id=nested_id, name="fixture-copy"
        )
        return group_id, [node_id, cloned_id]

    def test_tree_run_counts_fall_back_to_items_when_task_counters_are_sparse(
        self,
    ) -> None:
        """Tree progress must survive task rows that only store elapsed seconds."""
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="PAUSED")
        for index in range(6):
            self.store.add_item(
                WorkItem(
                    task_id=task_id,
                    item_id=f"tree-progress-{index}",
                    item_type="product",
                    url=f"https://fixture.example/product/{index}",
                    normalized_url=f"https://fixture.example/product/{index}",
                    stage="product",
                    state="DONE" if index < 2 else "PENDING",
                )
            )

        tree = self.client.get("/api/workbench/tree")
        self.assertEqual(tree.status_code, 200, tree.text)
        node = next(
            item for item in tree.json()["nodes"] if item["node_id"] == node_id
        )
        counts = node["current_run"]["counts"]
        self.assertEqual(counts["processed_products"], 2)
        self.assertEqual(counts["product_candidates"], 6)
        self.assertEqual(counts["pending_products"], 4)
        self.assertEqual(counts["pending"], 4)

        self.store.update_task(task_id, state="RUNNING")
        progress = self.client.get(
            "/api/workbench/progress",
            params=[("task_id", task_id), ("task_id", task_id), ("task_id", "missing")],
        )
        self.assertEqual(progress.status_code, 200, progress.text)
        payload = progress.json()
        self.assertGreaterEqual(payload["sampled_at_ms"], tree.json()["progress_sampled_at_ms"])
        self.assertEqual([item["task_id"] for item in payload["items"]], [task_id])
        self.assertEqual(payload["items"][0]["state"], "RUNNING")
        self.assertEqual(payload["items"][0]["counts"]["processed_products"], 2)
        self.assertEqual(payload["items"][0]["counts"]["product_candidates"], 6)
        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        stopped = self.client.get("/api/workbench/progress", params={"task_id": task_id})
        self.assertEqual(stopped.json()["items"], [])
        excess = self.client.get(
            "/api/workbench/progress", params=[("task_id", str(i)) for i in range(101)]
        )
        self.assertEqual(excess.status_code, 422)

    def test_workbench_state_returns_task_live_state_without_structure(self) -> None:
        group_id, node_id = self.create_task_node()
        initial = self.client.get("/api/workbench/state")
        self.assertEqual(initial.status_code, 200, initial.text)
        payload = initial.json()
        self.assertEqual(len(payload["nodes"]), 1)
        node = payload["nodes"][0]
        self.assertEqual(node["node_id"], node_id)
        self.assertIsNone(node["current_run"])
        self.assertIsNone(node["latest_sample_run"])
        self.assertIsNone(node["build"])
        self.assertNotIn("name", node)
        self.assertNotIn("definition", node)
        self.assertTrue(payload["revision"].endswith(":1"))
        scoped = self.client.get("/api/workbench/state", params={"node_id": node_id})
        self.assertEqual(scoped.json(), payload)
        excluded = self.client.get("/api/workbench/state", params={"node_id": group_id})
        self.assertEqual(excluded.json()["nodes"], [])

        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        active = self.client.get("/api/workbench/state").json()["nodes"][0]
        self.assertEqual(active["current_run"]["task_id"], task_id)
        self.assertEqual(active["current_run"]["state"], "QUEUED")

        self.store.create_build(
            BuildRecord(
                build_id="build-state",
                site_key="fixture.example",
                origin_task_id=node_id,
                state="VALIDATING",
                outcome=None,
            )
        )
        validating = self.client.get("/api/workbench/state").json()["nodes"][0]
        self.assertEqual(validating["build"]["build_id"], "build-state")
        self.assertEqual(validating["build"]["state"], "VALIDATING")

    def test_workbench_state_selects_latest_production_sample_and_current_site_build(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        date = "2026-12-06T12:00:00Z"
        with patch("ecom_crawler.runtime.store_workbench.utc_now", return_value=date):
            for task_id, state, sample_url in (
                ("prod-z", "RUNNING", ""),
                ("prod-a", "FINISHED", None),
                ("sample-a", "QUEUED", "https://fixture.example/product"),
            ):
                self.store.create_workbench_run(
                    Task(task_id, definition.rule_id, definition.rule_version, "product",
                         state=state, input={"sample_url": sample_url}),
                    node_id=node_id, request_id=task_id, request_json="{}",
                )
        for build_id, site_key in (
            ("first-on-site", definition.site_key),
            ("last-on-site", definition.site_key),
            ("old-site", "old.example"),
        ):
            self.store.create_build(
                BuildRecord(build_id, site_key, origin_task_id=node_id, created_at=date)
            )

        node = self.client.get("/api/workbench/state").json()["nodes"][0]
        tree_node = next(
            item for item in self.client.get("/api/workbench/tree").json()["nodes"]
            if item["node_id"] == node_id
        )
        self.assertEqual(node["current_run"]["task_id"], "prod-z")
        self.assertEqual(node["latest_sample_run"]["task_id"], "sample-a")
        self.assertEqual(node["build"]["build_id"], "last-on-site")
        self.assertEqual(tree_node["build"]["build_id"], node["build"]["build_id"])
        self.assertEqual(tree_node["run_count"], 3)
        self.assertEqual(tree_node["running_count"], 2)

    def test_workbench_state_revalidates_cached_response_after_same_second_change(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        task_id = started.json()["task"]["task_id"]
        url = f"/api/workbench/state?node_id={node_id}"
        before = self.client.get(url)
        headers = {"If-None-Match": before.headers["etag"]}
        cached = self.client.get(url, headers=headers)
        self.assertEqual(cached.status_code, 304)
        self.assertEqual(cached.content, b"")
        self.assertEqual(cached.headers["cache-control"], "private, no-cache")

        old_run = before.json()["nodes"][0]["current_run"]
        self.store.update_task(task_id, state="RUNNING", updated_at=old_run["updated_at"])
        after = self.client.get(url, headers=headers)
        self.assertEqual(after.status_code, 200)
        self.assertNotEqual(after.headers["etag"], before.headers["etag"])
        self.assertEqual(after.json()["revision"], before.json()["revision"])
        self.assertEqual(after.json()["nodes"][0]["current_run"]["state"], "RUNNING")

    def test_workbench_recent_paginates_with_stable_ties_and_keeps_scope_counts(self) -> None:
        date = "2026-12-06T12:00:00Z"
        for task_id, state, archived_at in (
            ("a", "QUEUED", None),
            ("b", "RUNNING", None),
            ("c", "FINISHED", None),
            ("d", "FINISHED", date),
        ):
            self.store.create_task(
                Task(task_id, "rule", "1", "product", state=state, created_at=date,
                     archived_at=archived_at, site_key="Straße.example")
            )
        self.store.dismiss_workbench_runs(["c"])
        recent = self.client.get("/api/workbench/recent?limit=1&offset=1").json()
        self.assertEqual([item["task_id"] for item in recent["items"]], ["a"])
        self.assertEqual(recent["total"], 2)
        self.assertEqual(recent["counts"], {"recent": 2, "running": 1, "queued": 1, "removed": 1})
        self.assertEqual(recent["unassigned_total"], 2)
        removed = self.client.get("/api/workbench/recent?scope=removed").json()
        self.assertEqual([item["task_id"] for item in removed["items"]], ["c"])
        self.assertTrue(removed["items"][0]["dismissed"])
        running = self.client.get("/api/workbench/recent?scope=running&q=STRASSE").json()
        self.assertEqual([item["task_id"] for item in running["items"]], ["b"])
        self.assertEqual(running["counts"], recent["counts"])

    def test_builds_summary_view_is_slim_and_default_stays_full(self) -> None:
        self.store.create_build(
            BuildRecord(
                build_id="build-summary-api",
                site_key="fixture.example",
                state="FINISHED",
                outcome="succeeded",
                rule_id="rule-summary",
                rule_version="2026.12.05-1",
                validation={
                    "status": "PASSED",
                    "candidate_smoke": {"valid_products": 6},
                    "regression": {"checked": 6},
                },
            )
        )
        summary = self.client.get("/api/builds?view=summary")
        self.assertEqual(summary.status_code, 200, summary.text)
        item = summary.json()["builds"][0]
        self.assertEqual(item["validation"], {"status": "PASSED"})
        self.assertEqual(item["rule"]["rule_id"], "rule-summary")
        self.assertNotIn("events", item)
        self.assertNotIn("repairs", item)
        self.assertNotIn("pending_permissions", item)

        full = self.client.get("/api/builds")
        self.assertEqual(full.status_code, 200, full.text)
        full_item = full.json()["builds"][0]
        self.assertEqual(
            full_item["validation"]["candidate_smoke"], {"valid_products": 6}
        )
        self.assertIn("events", full_item)

    def test_start_collects_only_the_defined_product_entry(self) -> None:
        origin = "http://fixture.example"
        entry = f"{origin}/p1.html"
        (self.rules_dir / "fixture.yaml").write_text(
            RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8"
        )
        requests: list[str] = []
        with fixture_server(proxy_origin=origin, requests=requests) as proxy:
            _, node_id = self.create_task_node(input_url=entry, proxy=proxy)
            started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
            self.assertEqual(started.status_code, 202, started.text)
            task_id = started.json()["task"]["task_id"]
            task = self.store.get_task(task_id)
            self.assertEqual(task.input.get("target_entry"), entry)

            worker = Worker(self.store, out_root=self.out_root, per_domain_rps=50)
            self.assertEqual(worker.run_once(), 1)
        self.assertEqual(requests, ["/p1.html"])
        self.assertEqual(self.store.get_task(task_id).state, "FINISHED")
        self.assertEqual(
            [(item.url, item.state) for item in self.store.items(task_id, "product")],
            [(entry, "DONE")],
        )

    def test_onboarding_start_persists_browser_assist(self) -> None:
        _, node_id = self.create_task_node(
            attach_rule=False, browser_assist=True
        )
        fake = FakeBuildManager(self.store)
        client = TestClient(
            create_app(
                self.db_path,
                self.out_root,
                self.rules_dir,
                build_manager=fake,
            ),
            headers=CLIENT_HEADERS,
        )

        preview = client.get(f"/api/workbench/tasks/{node_id}/start-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual(preview.json()["kind"], "onboarding")
        self.assertIsNone(preview.json()["browser"])
        self.assertTrue(preview.json()["browser_assist"])

        started = client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        build_id = started.json()["build"]["build_id"]
        build = self.store.get_build(build_id)
        self.assertIsNotNone(build)
        assert build is not None
        self.assertTrue(build.request.get("build_assist"))
        self.assertTrue(started.json()["build"]["build_assist"])

    def test_start_preview_reports_effective_headful_mode(self) -> None:
        _, node_id = self.create_task_node(
            attach_rule=False, browser_assist=True
        )
        template = (self.rules_dir / "fixture.yaml").read_text(encoding="utf-8")
        headful = template.replace(
            'default_engine: "static"', 'default_engine: "stealth"'
        ).replace("browser: false", "browser:\n    headless: false")
        self.attach_fixture_rule(node_id, rule_text=headful)

        preview = self.client.get(f"/api/workbench/tasks/{node_id}/start-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(
            body["browser"],
            {
                "required": True,
                "engines": ["stealth"],
                "headless": False,
                "assist_allowed": True,
                "rule_headless": False,
            },
        )
        self.assertTrue(
            any(
                warning["code"] == "HEADFUL_BROWSER"
                and warning["requires_ack"] is False
                for warning in body["warnings"]
            )
        )

    def test_start_preview_blocks_headful_rule_without_assist(self) -> None:
        _, node_id = self.create_task_node(attach_rule=False)
        template = (self.rules_dir / "fixture.yaml").read_text(encoding="utf-8")
        headful = template.replace(
            'default_engine: "static"', 'default_engine: "stealth"'
        ).replace("browser: false", "browser:\n    headless: false")
        self.attach_fixture_rule(node_id, rule_text=headful)

        preview = self.client.get(f"/api/workbench/tasks/{node_id}/start-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertFalse(body["can_start"])
        self.assertEqual(
            body["browser"],
            {
                "required": True,
                "engines": ["stealth"],
                "headless": True,
                "assist_allowed": False,
                "rule_headless": False,
            },
        )
        self.assertTrue(
            any(
                blocker["code"] == "HEADFUL_FORBIDDEN"
                for blocker in body["blockers"]
            )
        )
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 409, started.text)
        self.assertEqual(
            started.json()["error"]["code"], "HEADFUL_FORBIDDEN"
        )

    def test_task_browser_assist_round_trip(self) -> None:
        _, node_id = self.create_task_node(browser_assist=True)
        definition = self.store.get_workbench_task_def(node_id)
        self.assertIsNotNone(definition)
        assert definition is not None
        self.assertTrue(definition.browser_assist)
        preview = self.client.get(f"/api/workbench/tasks/{node_id}/start-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertTrue(preview.json()["browser_assist"])

        updated = self.client.patch(
            f"/api/workbench/tasks/{node_id}",
            json={"browser_assist": False},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertFalse(updated.json()["definition"]["browser_assist"])

    def test_start_preview_requires_formal_unlimited_ack(self) -> None:
        self.seed_active_rule("fixture.example")
        _, node_id = self.create_task_node()
        self.store.update_workbench_task(
            node_id,
            utc_now(),
            limits={
                "max_urls": None,
                "max_products": None,
                "max_seconds": None,
                "max_attempts": 1,
            },
        )

        preview = self.client.get(
            f"/api/workbench/tasks/{node_id}/start-preview"
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(body["kind"], "production")
        self.assertEqual(body["collection_mode"], "formal")
        self.assertTrue(body["can_start"])
        self.assertTrue(body["requires_confirmation"])
        self.assertTrue(body["acknowledge"]["unlimited_limits"])
        self.assertFalse(body["acknowledge"]["stale_rule"])
        self.assertIsNone(body["limits"]["max_products"])
        self.assertEqual(body["limits_source"]["max_products"], "task")
        self.assertIn(
            "FORMAL_UNLIMITED",
            {warning["code"] for warning in body["warnings"]},
        )

        blocked = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(
            blocked.json()["error"]["code"], "FORMAL_LIMITS_ACK_REQUIRED"
        )

        started = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"acknowledge_unlimited": True},
        )
        self.assertEqual(started.status_code, 202, started.text)
        task = self.store.get_task(started.json()["task"]["task_id"])
        self.assertIsNotNone(task)
        self.assertIsNone(task.input.get("max_products"))

    def test_start_preview_requires_stale_rule_ack(self) -> None:
        _, node_id = self.create_task_node()
        self.attach_passed_candidate(
            node_id,
            version="2026.11.29-1",
            build_id="build-stale-ack",
        )

        preview = self.client.get(
            f"/api/workbench/tasks/{node_id}/start-preview"
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertTrue(body["can_start"])
        self.assertTrue(body["requires_confirmation"])
        self.assertTrue(body["acknowledge"]["stale_rule"])
        self.assertFalse(body["acknowledge"]["unlimited_limits"])
        self.assertEqual(body["rule"]["task_version"], "2026.11.21-1")
        self.assertEqual(body["rule"]["active_version"], "2026.11.21-1")
        self.assertIn(
            "STALE_RULE",
            {warning["code"] for warning in body["warnings"]},
        )

        blocked = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(
            blocked.json()["error"]["code"], "STALE_RULE_ACK_REQUIRED"
        )

        started = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"acknowledge_stale": True},
        )
        self.assertEqual(started.status_code, 202, started.text)

    def test_start_with_sample_url_targets_that_product(self) -> None:
        origin = "http://fixture.example"
        (self.rules_dir / "fixture.yaml").write_text(
            RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8"
        )
        requests: list[str] = []
        with fixture_server(proxy_origin=origin, requests=requests) as proxy:
            _, node_id = self.create_task_node(input_url=f"{origin}/", proxy=proxy)
            started = self.client.post(
                f"/api/workbench/tasks/{node_id}/start",
                json={"sample_url": f"{origin}/p1.html"},
            )
            self.assertEqual(started.status_code, 202, started.text)
            task_id = started.json()["task"]["task_id"]
            task = self.store.get_task(task_id)
            self.assertEqual(task.input.get("sample_url"), f"{origin}/p1.html")
            self.assertEqual(
                task.input.get("target_entry"), f"{origin}/p1.html"
            )

            worker = Worker(self.store, out_root=self.out_root, per_domain_rps=50)
            self.assertEqual(worker.run_once(), 1)
        self.assertEqual(requests, ["/p1.html"])
        self.assertEqual(self.store.get_task(task_id).state, "FINISHED")
        self.assertEqual(
            [(item.url, item.state) for item in self.store.items(task_id, "product")],
            [(f"{origin}/p1.html", "DONE")],
        )
        page = self.client.get(
            f"/api/tasks/{task_id}/items",
            params={
                "kind": "product",
                "include_description": "true",
                "source_url": f"{origin}/p1.html",
            },
        )
        self.assertEqual(page.status_code, 200, page.text)
        self.assertEqual(page.json()["total"], 1)

    def test_start_with_seed_urls_skips_discovery(self) -> None:
        origin = "http://fixture.example"
        (self.rules_dir / "fixture.yaml").write_text(
            RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8"
        )
        requests: list[str] = []
        with fixture_server(proxy_origin=origin, requests=requests) as proxy:
            _, node_id = self.create_task_node(input_url=f"{origin}/", proxy=proxy)
            started = self.client.post(
                f"/api/workbench/tasks/{node_id}/start",
                json={
                    "seed_urls": [f"{origin}/p1.html", f"{origin}/p2.html"],
                },
            )
            self.assertEqual(started.status_code, 202, started.text)
            task_id = started.json()["task"]["task_id"]
            task = self.store.get_task(task_id)
            self.assertEqual(
                task.input.get("seed_urls"),
                [f"{origin}/p1.html", f"{origin}/p2.html"],
            )
            self.assertFalse(task.input.get("discover", True))
            self.assertTrue(task.input.get("targeted_retry"))
            self.assertEqual(task.input.get("run_scope"), "targeted")
            self.assertGreaterEqual(task.limits.get("max_seconds", 0), 600)

            worker = Worker(self.store, out_root=self.out_root, per_domain_rps=50)
            self.assertEqual(worker.run_once(), 1)
        self.assertEqual(requests, ["/p1.html", "/p2.html"])
        self.assertEqual(self.store.get_task(task_id).state, "FINISHED")
        self.assertEqual(
            sorted(item.url for item in self.store.items(task_id, "product")),
            [f"{origin}/p1.html", f"{origin}/p2.html"],
        )

    def test_task_detail_exposes_definition_runs_and_sample(self) -> None:
        origin = "http://fixture.example"
        (self.rules_dir / "fixture.yaml").write_text(
            RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8"
        )
        self.seed_active_rule("fixture.example")
        _, node_id = self.create_task_node(input_url=f"{origin}/")

        production = self.client.post(
            f"/api/workbench/tasks/{node_id}/start"
        )
        self.assertEqual(production.status_code, 202, production.text)
        production_id = production.json()["task"]["task_id"]
        self.store.update_task(
            production_id, state="FINISHED", outcome="COMPLETED"
        )

        sample = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"sample_url": f"{origin}/p1.html"},
        )
        self.assertEqual(sample.status_code, 202, sample.text)
        sample_id = sample.json()["task"]["task_id"]
        self.store.update_task(sample_id, state="FINISHED", outcome="PARTIAL")

        response = self.client.get(f"/api/workbench/tasks/{node_id}")
        self.assertEqual(response.status_code, 200, response.text)
        detail = response.json()
        self.assertEqual(detail["node"]["node_id"], node_id)
        self.assertEqual(detail["node"]["path"], "独立任务")
        self.assertEqual(detail["definition"]["rule_version"], "2026.11.21-1")
        self.assertEqual(detail["definition"]["limits"]["max_urls"], 10)
        self.assertEqual(
            (detail["rule"]["task_version"], detail["rule"]["active_version"]),
            ("2026.11.21-1", "2026.11.21-1"),
        )
        self.assertFalse(detail["rule"]["needs_update"])
        self.assertFalse(detail["rule"]["result_stale"])
        self.assertEqual(detail["run_total"], 2)
        self.assertEqual(detail["production_run_total"], 1)
        self.assertEqual(detail["sample_run_total"], 1)
        self.assertEqual(
            detail["latest_production_run"]["task_id"], production_id
        )
        self.assertEqual(detail["latest_sample_run"]["task_id"], sample_id)
        self.assertEqual(detail["current_run"]["task_id"], production_id)
        self.assertEqual(detail["current_result_run"]["task_id"], production_id)
        kinds = {run["task_id"]: run["run_kind"] for run in detail["runs"]}
        self.assertEqual(kinds[production_id], "production")
        self.assertEqual(kinds[sample_id], "sample")
        self.assertEqual(
            detail["actions"]["export_run_id"], production_id
        )
        self.assertEqual(
            detail["actions"]["export_source"], "latest_production"
        )
        self.assertTrue(detail["actions"]["can_start"])
        self.assertIsNone(detail["actions"]["blocked_reason"])
        production_run = next(
            run for run in detail["runs"] if run["task_id"] == production_id
        )
        self.assertTrue(production_run["is_delivery"])
        self.assertEqual(production_run["result_validity"], "CURRENT")

    def test_task_rule_source_returns_current_rule_yaml(self) -> None:
        origin = "http://fixture.example"
        (self.rules_dir / "fixture.yaml").write_text(
            RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8"
        )
        self.seed_active_rule("fixture.example")
        _, node_id = self.create_task_node(input_url=f"{origin}/")
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None

        response = self.client.get(f"/api/workbench/tasks/{node_id}/rule-source")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["kind"], "current")
        self.assertFalse(body["empty"])
        self.assertEqual(body["rule_id"], definition.rule_id)
        self.assertEqual(body["rule_version"], "2026.11.21-1")
        self.assertTrue(body["sha256_matches"])
        self.assertIn(f'rule_id: "{definition.rule_id}"', body["content"])

    def test_task_rule_activation_updates_pointer_and_audit(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        version = "2026.11.29-1"
        self.attach_fixture_rule(
            node_id,
            version=version,
            status="candidate",
            activate=False,
            source_build_id="build-task-candidate",
            parent_version=definition.rule_version,
        )
        target = self.store.get_rule_version(definition.rule_id, version)
        assert target is not None
        evidence = "e" * 64
        self.store.create_build(
            BuildRecord(
                build_id="build-task-candidate",
                site_key=definition.site_key,
                origin_task_id=node_id,
                state="FINISHED",
                outcome="succeeded",
                rule_id=definition.rule_id,
                rule_version=version,
                target_rule_version=version,
                target_rule_sha256=target.sha256,
                evidence_sha256=evidence,
                validation={
                    "status": "PASSED",
                    "evidence_sha256": evidence,
                    "candidate_smoke": {
                        "executed": True,
                        "valid_products": 1,
                        "failed_products": 0,
                    },
                    "regression": {
                        "required": False,
                        "executed": False,
                        "checked": 0,
                        "regressions": [],
                    },
                },
            )
        )
        self.store.update_workbench_task(
            node_id,
            utc_now(),
            rule_version=definition.rule_version,
            rule_path=definition.rule_path,
        )

        payload = {
            "request_id": "task-activate-1",
            "rule_version": version,
            "expected_current_version": definition.rule_version,
        }
        activated = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/activate",
            json=payload,
        )
        self.assertEqual(activated.status_code, 200, activated.text)
        body = activated.json()
        self.assertEqual(body["task"]["current"]["rule_version"], version)
        self.assertEqual(body["activation"]["to_version"], version)
        self.assertEqual(body["activation"]["node_id"], node_id)
        self.assertEqual(
            self.store.get_workbench_task_def(node_id).rule_version, version
        )
        self.assertEqual(self.store.list_site_rules(), [])

        replay = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/activate",
            json=payload,
        )
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(
            replay.json()["activation"]["activation_id"],
            body["activation"]["activation_id"],
        )
        self.assertEqual(
            len(self.store.list_task_rule_activations(node_id)), 1
        )

        rules = self.client.get(f"/api/workbench/tasks/{node_id}/rules")
        self.assertEqual(rules.status_code, 200, rules.text)
        rules_body = rules.json()
        self.assertEqual(rules_body["rule_id"], definition.rule_id)
        self.assertEqual(rules_body["current"]["rule_version"], version)
        self.assertTrue(
            any(item["rule_version"] == version for item in rules_body["versions"])
        )

    def test_task_rule_activation_advances_only_linked_feedback(self) -> None:
        _, node_id = self.create_task_node()
        run_id = self.start_finished_run(node_id)
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        feedback_ids = []
        for suffix in ("linked", "other"):
            created = self.client.post(
                f"/api/tasks/{run_id}/feedback",
                json={
                    "request_id": f"task-activation-feedback-{suffix}",
                    "category": "OTHER",
                    "expectation": f"activation feedback {suffix}",
                },
            )
            self.assertEqual(created.status_code, 201, created.text)
            feedback_ids.append(created.json()["feedback"]["feedback_id"])
        linked_id, other_id = feedback_ids
        version = "2026.11.29-linked"
        self.attach_passed_candidate(
            node_id,
            version=version,
            build_id="build-linked-candidate",
            parent_version=definition.rule_version,
            feedback_id=linked_id,
            feedback_ids=[linked_id],
        )
        self.store.update_feedback(
            linked_id,
            status="AWAITING_ACTIVATION",
            repair_build_id="build-linked-candidate",
        )
        self.store.update_feedback(other_id, status="AWAITING_ACTIVATION")

        payload = {
            "request_id": "task-activate-linked-feedback",
            "rule_version": version,
            "expected_current_version": definition.rule_version,
        }
        activated = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/activate",
            json=payload,
        )
        self.assertEqual(activated.status_code, 200, activated.text)
        linked = self.store.get_feedback(linked_id)
        other = self.store.get_feedback(other_id)
        assert linked is not None and other is not None
        self.assertEqual(linked.status, "AWAITING_RERUN")
        self.assertEqual(other.status, "AWAITING_ACTIVATION")

        replay = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/activate",
            json=payload,
        )
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(
            len(self.store.list_task_rule_activations(node_id)), 1
        )
        self.assertEqual(
            self.store.get_feedback(linked_id).status, "AWAITING_RERUN"
        )

    def test_task_rule_activation_rejects_foreign_feedback(self) -> None:
        _, node_id = self.create_task_node()
        _, other_node = self.create_task_node()
        other_run = self.start_finished_run(other_node)
        created = self.client.post(
            f"/api/tasks/{other_run}/feedback",
            json={
                "request_id": "foreign-feedback",
                "category": "OTHER",
                "expectation": "foreign task feedback",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        foreign_id = created.json()["feedback"]["feedback_id"]
        self.store.update_feedback(foreign_id, status="AWAITING_ACTIVATION")
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        version = "2026.11.29-foreign"
        self.attach_passed_candidate(
            node_id,
            version=version,
            build_id="build-foreign-feedback",
            parent_version=definition.rule_version,
        )
        rejected = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/activate",
            json={
                "request_id": "task-activate-foreign-feedback",
                "rule_version": version,
                "expected_current_version": definition.rule_version,
                "feedback_id": foreign_id,
            },
        )
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertEqual(
            self.store.get_workbench_task_def(node_id).rule_version,
            definition.rule_version,
        )
        self.assertEqual(
            self.store.get_feedback(foreign_id).status, "AWAITING_ACTIVATION"
        )

    def test_task_rule_activation_uses_candidate_regression_baseline(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        active_version = self.store.get_rule_version(
            definition.rule_id, definition.rule_version
        )
        assert active_version is not None
        passed_validation = {
            "status": "PASSED",
            "candidate_smoke": {
                "executed": True,
                "valid_products": 1,
                "failed_products": 0,
            },
            "regression": {
                "required": True,
                "executed": True,
                "checked": 3,
                "required_checked": 3,
                "regressions": [],
            },
        }
        failed_version = "2026.11.29-failed"
        self.attach_fixture_rule(
            node_id,
            version=failed_version,
            status="candidate",
            activate=False,
            source_build_id="build-failed-candidate",
            parent_version=definition.rule_version,
        )
        continuation_version = "2026.11.29-continuation"
        self.attach_passed_candidate(
            node_id,
            version=continuation_version,
            build_id="build-continuation-candidate",
            parent_version=failed_version,
            validation=passed_validation,
            request={
                "regression_rule_version": definition.rule_version,
                "regression_rule_sha256": active_version.sha256,
            },
        )
        activated = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/activate",
            json={
                "request_id": "task-activate-continuation",
                "rule_version": continuation_version,
                "expected_current_version": definition.rule_version,
            },
        )
        self.assertEqual(activated.status_code, 200, activated.text)
        self.assertEqual(
            self.store.get_workbench_task_def(node_id).rule_version,
            continuation_version,
        )

        stale_version = "2026.11.29-stale-baseline"
        self.attach_passed_candidate(
            node_id,
            version=stale_version,
            build_id="build-stale-baseline-candidate",
            parent_version=continuation_version,
            validation=passed_validation,
            request={
                "regression_rule_version": definition.rule_version,
                "regression_rule_sha256": active_version.sha256,
            },
        )
        rejected = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/activate",
            json={
                "request_id": "task-activate-stale-baseline",
                "rule_version": stale_version,
                "expected_current_version": continuation_version,
            },
        )
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertEqual(
            rejected.json()["error"]["code"], "TASK_RULE_CONFLICT"
        )
        self.assertEqual(
            self.store.get_workbench_task_def(node_id).rule_version,
            continuation_version,
        )

    def test_task_rules_reports_pending_update(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        version = "2026.11.29-2"
        self.attach_passed_candidate(
            node_id,
            version=version,
            build_id="build-task-pending",
            parent_version=definition.rule_version,
        )

        response = self.client.get(f"/api/workbench/tasks/{node_id}/rules")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["pending_update"]["rule_version"], version)
        self.assertEqual(body["latest_candidate"]["rule_version"], version)
        self.assertIsNone(body["previous"])
        self.assertFalse(body["can_restore"])
        self.assertTrue(body["needs_update"])

    def test_task_rule_restore_previous_restores_pointer_and_audit(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        original_version = definition.rule_version
        version = "2026.11.29-3"
        self.attach_passed_candidate(
            node_id,
            version=version,
            build_id="build-task-restore",
            parent_version=definition.rule_version,
        )

        activated = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/activate",
            json={
                "request_id": "task-activate-before-restore",
                "rule_version": version,
                "expected_current_version": original_version,
            },
        )
        self.assertEqual(activated.status_code, 200, activated.text)

        rules = self.client.get(f"/api/workbench/tasks/{node_id}/rules")
        self.assertEqual(rules.status_code, 200, rules.text)
        rules_body = rules.json()
        self.assertEqual(rules_body["current"]["rule_version"], version)
        self.assertEqual(rules_body["previous"]["rule_version"], original_version)
        self.assertTrue(rules_body["can_restore"])

        restore_payload = {
            "request_id": "task-rule-restore-1",
            "expected_current_version": version,
        }
        restored = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/restore-previous",
            json=restore_payload,
        )
        self.assertEqual(restored.status_code, 200, restored.text)
        restored_body = restored.json()
        self.assertTrue(restored_body["restored"])
        self.assertEqual(
            restored_body["task"]["current"]["rule_version"], original_version
        )
        self.assertEqual(restored_body["activation"]["action"], "restore")
        self.assertEqual(restored_body["activation"]["from_version"], version)
        self.assertEqual(restored_body["activation"]["to_version"], original_version)
        self.assertEqual(
            self.store.get_workbench_task_def(node_id).rule_version,
            original_version,
        )

        replay = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/restore-previous",
            json=restore_payload,
        )
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(
            replay.json()["activation"]["activation_id"],
            restored_body["activation"]["activation_id"],
        )
        self.assertEqual(
            len(self.store.list_task_rule_activations(node_id)), 2
        )

        _, no_history_node = self.create_task_node()
        no_previous = self.client.post(
            f"/api/workbench/tasks/{no_history_node}/rule/restore-previous",
            json={"request_id": "task-rule-restore-none"},
        )
        self.assertEqual(no_previous.status_code, 409, no_previous.text)
        self.assertEqual(
            no_previous.json()["error"]["code"], "NO_PREVIOUS_RULE"
        )

    def test_task_rule_switch_current_accepts_any_activated_version(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        original_version = definition.rule_version
        version = "2026.11.29-4"
        self.attach_passed_candidate(
            node_id,
            version=version,
            build_id="build-task-switch",
            parent_version=definition.rule_version,
        )

        activated = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/activate",
            json={
                "request_id": "task-activate-before-switch",
                "rule_version": version,
                "expected_current_version": original_version,
            },
        )
        self.assertEqual(activated.status_code, 200, activated.text)

        switched = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/switch-current",
            json={
                "request_id": "task-rule-switch-1",
                "rule_version": original_version,
                "expected_current_version": version,
            },
        )
        self.assertEqual(switched.status_code, 200, switched.text)
        body = switched.json()
        self.assertTrue(body["switched"])
        self.assertEqual(
            body["task"]["current"]["rule_version"], original_version
        )
        self.assertEqual(body["activation"]["action"], "switch")
        self.assertEqual(body["activation"]["from_version"], version)
        self.assertEqual(body["activation"]["to_version"], original_version)
        self.assertEqual(
            self.store.get_workbench_task_def(node_id).rule_version,
            original_version,
        )

        replay = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/switch-current",
            json={
                "request_id": "task-rule-switch-1",
                "rule_version": original_version,
                "expected_current_version": version,
            },
        )
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(
            replay.json()["activation"]["activation_id"],
            body["activation"]["activation_id"],
        )

        already = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/switch-current",
            json={
                "request_id": "task-rule-switch-same",
                "rule_version": original_version,
                "expected_current_version": original_version,
            },
        )
        self.assertEqual(already.status_code, 409, already.text)
        self.assertEqual(already.json()["error"]["code"], "RULE_ALREADY_CURRENT")

        stale_expectation = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/switch-current",
            json={
                "request_id": "task-rule-switch-stale",
                "rule_version": version,
                "expected_current_version": version,
            },
        )
        self.assertEqual(stale_expectation.status_code, 409, stale_expectation.text)
        self.assertEqual(
            stale_expectation.json()["error"]["code"], "TASK_RULE_CONFLICT"
        )

    def test_task_rule_switch_rejects_candidate_and_missing_versions(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        version = "2026.11.29-5"
        self.attach_passed_candidate(
            node_id,
            version=version,
            build_id="build-task-switch-candidate",
            parent_version=definition.rule_version,
        )

        rejected = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/switch-current",
            json={"request_id": "task-rule-switch-candidate", "rule_version": version},
        )
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertEqual(rejected.json()["error"]["code"], "RULE_STATUS")

        missing = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/switch-current",
            json={
                "request_id": "task-rule-switch-missing",
                "rule_version": "2026.11.29-9",
            },
        )
        self.assertEqual(missing.status_code, 404, missing.text)
        self.assertEqual(missing.json()["error"]["code"], "RULE_NOT_FOUND")

    def test_start_preview_and_start_accept_a_historical_rule_version(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        current_version = definition.rule_version
        historical_version = "2026.11.20-1"
        self.attach_fixture_rule(
            node_id,
            version=historical_version,
            status="superseded",
            activate=False,
        )

        preview = self.client.get(
            f"/api/workbench/tasks/{node_id}/start-preview",
            params={"rule_version": historical_version},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertTrue(body["can_start"])
        self.assertTrue(body["requires_historical_ack"])
        self.assertEqual(body["rule"]["task_version"], historical_version)
        self.assertEqual(body["rule"]["current_version"], current_version)
        self.assertFalse(body["rule"]["is_current"])
        self.assertTrue(body["rule"]["historical"])
        self.assertTrue(body["acknowledge"]["historical_rule"])
        self.assertFalse(body["acknowledge"]["stale_rule"])
        self.assertIn(
            "HISTORICAL_RULE",
            {warning["code"] for warning in body["warnings"]},
        )

        blocked = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"rule_version": historical_version},
        )
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(
            blocked.json()["error"]["code"], "HISTORICAL_RULE_ACK_REQUIRED"
        )
        self.assertIn("preview", blocked.json()["error"]["details"])

        started = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={
                "rule_version": historical_version,
                "acknowledge_historical": True,
            },
        )
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        task = self.store.get_task(task_id)
        assert task is not None
        self.assertEqual(task.plan_version, historical_version)
        self.assertEqual(task.input.get("rule_version_override"), historical_version)
        self.assertEqual(
            task.input.get("rule_version_override_reason"), "historical_rule_run"
        )
        historical_record = self.store.get_rule_version(
            definition.rule_id, historical_version
        )
        assert historical_record is not None
        self.assertEqual(task.rule_sha256, historical_record.sha256)
        self.assertTrue(task.rule_path and task.rule_path.endswith(f"{historical_version}.yaml"))
        self.assertEqual(
            self.store.get_workbench_task_def(node_id).rule_version, current_version
        )

        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        self.write_cleanup_files(task_id)
        detail = self.client.get(f"/api/workbench/tasks/{node_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        data = detail.json()["data"]
        self.assertEqual(data["validity"], "STALE_RULE")
        self.assertEqual(data["stale_export_run_id"], task_id)
        self.assertEqual(data["current"]["rule_version"], historical_version)
        self.assertEqual(data["current"]["task_id"], task_id)

    def test_start_preview_rejects_unusable_rule_version_argument(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        candidate_version = "2026.11.29-6"
        self.attach_passed_candidate(
            node_id,
            version=candidate_version,
            build_id="build-start-candidate",
            parent_version=definition.rule_version,
        )

        candidate_preview = self.client.get(
            f"/api/workbench/tasks/{node_id}/start-preview",
            params={"rule_version": candidate_version},
        )
        self.assertEqual(candidate_preview.status_code, 200, candidate_preview.text)
        candidate_body = candidate_preview.json()
        self.assertFalse(candidate_body["can_start"])
        self.assertIn(
            "RULE_STATUS",
            {blocker["code"] for blocker in candidate_body["blockers"]},
        )
        candidate_start = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={
                "rule_version": candidate_version,
                "acknowledge_historical": True,
            },
        )
        self.assertEqual(candidate_start.status_code, 409, candidate_start.text)
        self.assertEqual(candidate_start.json()["error"]["code"], "RULE_STATUS")

        missing_start = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"rule_version": "2026.11.29-99"},
        )
        self.assertEqual(missing_start.status_code, 404, missing_start.text)
        self.assertEqual(missing_start.json()["error"]["code"], "RULE_NOT_FOUND")

        missing_preview = self.client.get(
            f"/api/workbench/tasks/{node_id}/start-preview",
            params={"rule_version": "2026.11.29-99"},
        )
        self.assertEqual(missing_preview.status_code, 200, missing_preview.text)
        missing_codes = [
            blocker["code"] for blocker in missing_preview.json()["blockers"]
        ]
        self.assertEqual(missing_codes, ["RULE_NOT_FOUND"])

        current_preview = self.client.get(
            f"/api/workbench/tasks/{node_id}/start-preview",
            params={"rule_version": definition.rule_version},
        )
        self.assertEqual(current_preview.status_code, 200, current_preview.text)
        current_body = current_preview.json()
        self.assertTrue(current_body["rule"]["is_current"])
        self.assertFalse(current_body["requires_historical_ack"])
        self.assertFalse(current_body["acknowledge"]["historical_rule"])

    def test_task_rules_endpoint_handles_a_candidate(self) -> None:
        origin = "http://fixture.example"
        (self.rules_dir / "fixture.yaml").write_text(
            RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8"
        )
        self.seed_active_rule("fixture.example")
        _, node_id = self.create_task_node(input_url=f"{origin}/")
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        digest = hashlib.sha256(
            (self.rules_dir / "fixture.yaml").read_bytes()
        ).hexdigest()
        self.store.create_rule_version(
            RuleVersion(
                rule_id=definition.rule_id,
                rule_version="2026.11.22-1",
                sha256=digest,
                path=definition.rule_path,
                status="candidate",
                created_at=utc_now(),
            )
        )

        response = self.client.get(f"/api/workbench/tasks/{node_id}/rules")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertFalse(body["needs_update"])
        self.assertIsNone(body["pending_update"])
        self.assertEqual(body["candidates"][0]["rule_version"], "2026.11.22-1")

    def test_task_rule_source_returns_empty_template_without_rule(self) -> None:
        group_id = self.create_group("空模板")
        created = self.client.post(
            "/api/workbench/tasks",
            json={
                "name": "empty.example",
                "input_url": "https://empty.example/",
                "parent_id": group_id,
                "task_type": "product",
                "collection_mode": "formal",
                "country": "FR",
                "language": "fr-FR",
                "market": "FR",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        node_id = created.json()["node"]["node_id"]

        response = self.client.get(f"/api/workbench/tasks/{node_id}/rule-source")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["kind"], "template")
        self.assertTrue(body["empty"])
        self.assertIsNone(body["path"])
        self.assertIn("空采集任务模板", body["content"])
        self.assertIn("empty.example", body["content"])
        self.assertIn("discovery:", body["content"])

    def test_task_rule_source_reports_missing_file(self) -> None:
        origin = "http://fixture.example"
        rule_path = self.rules_dir / "fixture.yaml"
        rule_path.write_text(
            RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8"
        )
        self.seed_active_rule("fixture.example")
        _, node_id = self.create_task_node(input_url=f"{origin}/")
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        (self.rules_dir / definition.rule_path).unlink()

        response = self.client.get(f"/api/workbench/tasks/{node_id}/rule-source")
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(response.json()["error"]["code"], "RULE_SOURCE_MISSING")

    def test_task_detail_separates_current_run_from_current_result(self) -> None:
        origin = "http://fixture.example"
        (self.rules_dir / "fixture.yaml").write_text(
            RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8"
        )
        self.seed_active_rule("fixture.example")
        _, node_id = self.create_task_node(input_url=f"{origin}/")

        first = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(first.status_code, 202, first.text)
        first_id = first.json()["task"]["task_id"]
        self.store.update_task(
            first_id,
            state="FINISHED",
            outcome="COMPLETED",
            started_at="2026-11-30T00:00:00Z",
        )

        second = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(second.status_code, 202, second.text)
        second_id = second.json()["task"]["task_id"]

        detail = self.client.get(f"/api/workbench/tasks/{node_id}").json()
        self.assertEqual(detail["current_run"]["task_id"], second_id)
        self.assertEqual(detail["current_run"]["state"], "QUEUED")
        self.assertEqual(detail["current_result_run"]["task_id"], first_id)
        self.assertEqual(detail["actions"]["export_run_id"], first_id)
        self.assertEqual(detail["latest_production_run"]["task_id"], second_id)

    def test_task_data_prefers_formal_full_run_and_keeps_auxiliary(self) -> None:
        origin = "http://fixture.example"
        (self.rules_dir / "fixture.yaml").write_text(
            RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8"
        )
        self.seed_active_rule("fixture.example")
        _, node_id = self.create_task_node(input_url=f"{origin}/")

        full = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(full.status_code, 202, full.text)
        full_id = full.json()["task"]["task_id"]
        self.store.update_task(
            full_id,
            state="FINISHED",
            outcome="COMPLETED",
            counters={"valid_products": 5, "failed_products": 1},
            finished_at="2026-12-01T00:00:00Z",
        )

        targeted = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"seed_urls": [f"{origin}/p1.html", f"{origin}/p2.html"]},
        )
        self.assertEqual(targeted.status_code, 202, targeted.text)
        targeted_id = targeted.json()["task"]["task_id"]
        self.store.update_task(
            targeted_id,
            state="FINISHED",
            outcome="COMPLETED",
            counters={"valid_products": 2, "failed_products": 0},
            finished_at="2026-12-02T00:00:00Z",
        )

        sample = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"sample_url": f"{origin}/p1.html"},
        )
        self.assertEqual(sample.status_code, 202, sample.text)
        sample_id = sample.json()["task"]["task_id"]
        self.store.update_task(
            sample_id,
            state="FINISHED",
            outcome="COMPLETED",
            counters={"valid_products": 1, "failed_products": 0},
            finished_at="2026-12-03T00:00:00Z",
        )

        detail = self.client.get(f"/api/workbench/tasks/{node_id}").json()
        data = detail["data"]
        self.assertEqual(data["validity"], "CURRENT")
        self.assertEqual(data["current"]["task_id"], full_id)
        self.assertEqual(data["current"]["counts"]["valid_products"], 5)
        self.assertEqual(data["auxiliary"]["targeted"]["task_id"], targeted_id)
        self.assertEqual(data["auxiliary"]["sample"]["task_id"], sample_id)

        tree = self.client.get("/api/workbench/tree").json()
        node = next(item for item in tree["nodes"] if item["node_id"] == node_id)
        self.assertEqual(node["data_count"], 5)
        self.assertEqual(node["data_validity"], "CURRENT")

    def test_task_data_keeps_finished_partial_as_partial_current(self) -> None:
        origin = "http://fixture.example"
        (self.rules_dir / "fixture.yaml").write_text(
            RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8"
        )
        self.seed_active_rule("fixture.example")
        _, node_id = self.create_task_node(input_url=f"{origin}/")
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        run_id = started.json()["task"]["task_id"]
        self.store.update_task(
            run_id,
            state="FINISHED",
            outcome="PARTIAL",
            counters={"valid_products": 6518, "failed_products": 77},
            finished_at="2026-12-01T00:00:00Z",
        )

        data = self.client.get(f"/api/workbench/tasks/{node_id}").json()["data"]
        self.assertEqual(data["validity"], "PARTIAL")
        self.assertEqual(data["current"]["task_id"], run_id)
        self.assertEqual(data["current"]["counts"]["valid_products"], 6518)
        self.assertEqual(data["export_run_id"], run_id)
        self.assertTrue(data["exportable"])

        tree = self.client.get("/api/workbench/tree").json()
        node = next(item for item in tree["nodes"] if item["node_id"] == node_id)
        self.assertEqual(node["data_count"], 6518)
        self.assertEqual(node["data_validity"], "PARTIAL")

    def test_task_data_marks_old_rule_stale_and_clears(self) -> None:
        origin = "http://fixture.example"
        (self.rules_dir / "fixture.yaml").write_text(
            RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8"
        )
        self.seed_active_rule("fixture.example")
        _, node_id = self.create_task_node(input_url=f"{origin}/")
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        run_id = started.json()["task"]["task_id"]
        self.store.update_task(
            run_id,
            state="FINISHED",
            outcome="COMPLETED",
            counters={"valid_products": 3, "failed_products": 0},
            finished_at="2026-12-01T00:00:00Z",
        )

        self.attach_fixture_rule(node_id, version="2026.12.05-1", activate=True)
        stale = self.client.get(f"/api/workbench/tasks/{node_id}").json()["data"]
        self.assertEqual(stale["validity"], "STALE_RULE")
        self.assertEqual(stale["current"]["task_id"], run_id)
        self.assertIsNone(stale["export_run_id"])
        self.assertEqual(stale["stale_export_run_id"], run_id)
        self.assertEqual(
            self.client.get(f"/api/workbench/tasks/{node_id}").json()["actions"][
                "export_run_id"
            ],
            None,
        )

        cleared = self.client.post(
            f"/api/workbench/tasks/{node_id}/data/clear",
            json={"request_id": "task-data-clear-1"},
        )
        self.assertEqual(cleared.status_code, 200, cleared.text)
        cleared_body = cleared.json()
        self.assertTrue(cleared_body["cleared"])
        self.assertEqual(cleared_body["cleanup"]["status"], "DONE")
        self.assertIsNotNone(cleared_body["dataset_reset_at"])

        empty = self.client.get(f"/api/workbench/tasks/{node_id}").json()["data"]
        self.assertEqual(empty["validity"], "EMPTY")
        self.assertIsNone(empty["current"])
        self.assertIsNotNone(self.store.get_task(run_id))

        replay = self.client.post(
            f"/api/workbench/tasks/{node_id}/data/clear",
            json={"request_id": "task-data-clear-1"},
        )
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(
            replay.json()["cleanup"]["cleanup_id"],
            cleared_body["cleanup"]["cleanup_id"],
        )

    def test_start_blocks_when_site_has_active_build(self) -> None:
        origin = "http://fixture.example"
        (self.rules_dir / "fixture.yaml").write_text(
            RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8"
        )
        self.seed_active_rule("fixture.example")
        _, node_id = self.create_task_node(input_url=f"{origin}/")
        self.store.create_build(
            BuildRecord(
                build_id="build-active-start",
                site_key="fixture.example",
                state="RUNNING",
            )
        )

        blocked = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(blocked.status_code, 409, blocked.text)
        body = blocked.json()
        self.assertEqual(body["error"]["code"], "BUILD_ACTIVE")
        self.assertEqual(body["error"]["details"]["build_id"], "build-active-start")

    def test_feedback_rerun_keeps_workbench_ownership(self) -> None:
        node_id = self.create_task_node()[1]
        self.seed_active_rule("fixture.example")
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        run_id = started.json()["task"]["task_id"]
        self.store.update_task(run_id, state="FINISHED", outcome="COMPLETED")

        created = self.client.post(
            f"/api/tasks/{run_id}/feedback",
            json={
                "request_id": "feedback-rerun-owner",
                "category": "OTHER",
                "expectation": "复跑后仍属于原任务",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        feedback_id = created.json()["feedback"]["feedback_id"]
        self.store.update_feedback(feedback_id, status="AWAITING_RERUN")

        rerun = self.client.post(
            f"/api/feedback/{feedback_id}/rerun",
            json={"request_id": "rerun-owner-request"},
        )
        self.assertEqual(rerun.status_code, 202, rerun.text)
        rerun_id = rerun.json()["task"]["task_id"]
        self.assertRegex(
            rerun_id,
            r"^web-fixture\.example-\d{8}-\d{6}-[0-9a-f]{6}$",
        )
        task = self.store.get_task(rerun_id)
        assert task is not None
        self.assertEqual(task.market, "GB")
        self.assertEqual(task.input.get("market"), "GB")
        self.assertEqual(task.input.get("locale"), "en-GB")
        connection = sqlite3.connect(self.db_path)
        try:
            row = connection.execute(
                "SELECT request_json FROM task_requests WHERE request_id = ?",
                ("rerun-owner-request",),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        request_payload = json.loads(str(row[0]))
        self.assertEqual(request_payload["market"], "GB")
        self.assertEqual(request_payload["locale"], "en-GB")
        mapped = self.store.get_workbench_run(rerun_id)
        self.assertIsNotNone(mapped)
        self.assertEqual(mapped.node_id, node_id)
        self.assertEqual(
            self.store.get_feedback(feedback_id).rerun_task_id, rerun_id
        )

    def test_feedback_rerun_and_adoption_use_task_rule_without_site_rules(
        self,
    ) -> None:
        origin = "http://fixture.example"
        (self.rules_dir / "fixture.yaml").write_text(
            RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8"
        )
        _, node_id = self.create_task_node(input_url=f"{origin}/")
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        active_rule = self.store.get_rule_version(
            definition.rule_id, definition.rule_version
        )
        assert active_rule is not None
        self.assertEqual(self.store.list_site_rules(), [])

        full_id = self.start_finished_run(node_id)
        targeted = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={
                "seed_urls": [f"{origin}/p1.html", f"{origin}/p2.html"],
                "acknowledge_unlimited": True,
            },
        )
        self.assertEqual(targeted.status_code, 202, targeted.text)
        targeted_id = targeted.json()["task"]["task_id"]
        self.store.update_task(
            targeted_id,
            state="FINISHED",
            outcome="COMPLETED",
            started_at="2026-12-01T00:00:00Z",
            finished_at="2026-12-01T00:01:00Z",
        )
        self.write_cleanup_files(targeted_id)
        created = self.client.post(
            f"/api/tasks/{targeted_id}/feedback",
            json={
                "request_id": "targeted-feedback-rerun",
                "category": "OTHER",
                "expectation": "targeted rerun stays targeted",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        feedback_id = created.json()["feedback"]["feedback_id"]
        self.store.update_feedback(feedback_id, status="AWAITING_RERUN")

        rerun = self.client.post(
            f"/api/feedback/{feedback_id}/rerun",
            json={"request_id": "task-rule-rerun"},
        )
        self.assertEqual(rerun.status_code, 202, rerun.text)
        rerun_id = rerun.json()["task"]["task_id"]
        task = self.store.get_task(rerun_id)
        assert task is not None
        self.assertEqual(task.plan_id, definition.rule_id)
        self.assertEqual(task.plan_version, definition.rule_version)
        self.assertEqual(task.rule_sha256, active_rule.sha256)
        self.assertEqual(task.input.get("workbench_node_id"), node_id)
        self.assertEqual(task.input.get("run_scope"), "targeted")
        self.assertEqual(
            task.input.get("seed_urls"),
            [f"{origin}/p1.html", f"{origin}/p2.html"],
        )
        self.assertIs(task.input.get("discover"), False)
        self.assertEqual(task.input.get("collection_mode"), "formal")
        mapped = self.store.get_workbench_run(rerun_id)
        assert mapped is not None
        self.assertEqual(mapped.node_id, node_id)
        self.assertEqual(self.store.list_site_rules(), [])
        pending = self.store.get_feedback(feedback_id)
        assert pending is not None
        self.assertEqual(pending.status, "RERUN_PENDING")
        self.assertEqual(pending.rerun_task_id, rerun_id)

        self.store.update_task(
            rerun_id,
            state="FINISHED",
            outcome="COMPLETED",
            started_at="2026-12-01T00:02:00Z",
            finished_at="2026-12-01T00:03:00Z",
        )
        self.write_cleanup_files(rerun_id)
        data = self.client.get(f"/api/workbench/tasks/{node_id}").json()["data"]
        self.assertEqual(data["current"]["task_id"], full_id)
        self.assertEqual(data["auxiliary"]["targeted"]["task_id"], rerun_id)

        stale_version = "2026.12.01-stale-rerun-rule"
        self.attach_passed_candidate(
            node_id,
            version=stale_version,
            build_id="build-stale-rerun-rule",
            parent_version=definition.rule_version,
        )
        activated_stale = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/activate",
            json={
                "request_id": "activate-stale-rerun-rule",
                "rule_version": stale_version,
                "expected_current_version": definition.rule_version,
            },
        )
        self.assertEqual(activated_stale.status_code, 200, activated_stale.text)
        rejected = self.client.post(
            f"/api/feedback/{feedback_id}/resolve",
            json={
                "request_id": "adopt-stale-rerun",
                "resolution": "RESOLVED",
                "note": "must reject stale rule",
            },
        )
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertEqual(
            rejected.json()["error"]["code"], "INVALID_FEEDBACK_STATE"
        )
        self.assertEqual(self.store.get_feedback(feedback_id).status, "RERUN_PENDING")

        restored = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/restore-previous",
            json={
                "request_id": "restore-before-adopt-rerun",
                "expected_current_version": stale_version,
            },
        )
        self.assertEqual(restored.status_code, 200, restored.text)
        adopted = self.client.post(
            f"/api/feedback/{feedback_id}/resolve",
            json={
                "request_id": "adopt-current-rerun",
                "resolution": "RESOLVED",
                "note": "task-owned rerun adopted",
            },
        )
        self.assertEqual(adopted.status_code, 200, adopted.text)
        self.assertEqual(adopted.json()["feedback"]["status"], "RESOLVED")
        self.assertEqual(self.store.list_site_rules(), [])

    def test_feedback_rerun_rejects_changed_task_rule_file(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        run_id = self.start_finished_run(node_id)
        created = self.client.post(
            f"/api/tasks/{run_id}/feedback",
            json={
                "request_id": "hash-feedback-rerun",
                "category": "OTHER",
                "expectation": "rule file changed before rerun",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        feedback_id = created.json()["feedback"]["feedback_id"]
        self.store.update_feedback(feedback_id, status="AWAITING_RERUN")
        rule_file = self.rules_dir / definition.rule_path
        rule_file.write_text(
            rule_file.read_text(encoding="utf-8") + "\n# changed after activation\n",
            encoding="utf-8",
        )
        rejected = self.client.post(
            f"/api/feedback/{feedback_id}/rerun",
            json={"request_id": "rerun-hash-mismatch"},
        )
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertEqual(
            rejected.json()["error"]["code"], "RULE_HASH_MISMATCH"
        )
        self.assertEqual(self.store.get_feedback(feedback_id).status, "AWAITING_RERUN")
        self.assertEqual(len(self.store.list_workbench_task_runs()), 1)

    def test_task_runs_include_production_and_sample_runs(self) -> None:
        node_id = self.create_task_node()[1]
        production = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(production.status_code, 202, production.text)
        production_id = production.json()["task"]["task_id"]
        self.store.update_task(
            production_id, state="FINISHED", outcome="COMPLETED"
        )
        self.store.dismiss_workbench_runs([production_id])

        sample = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"sample_url": "https://fixture.example/p1.html"},
        )
        self.assertEqual(sample.status_code, 202, sample.text)
        sample_id = sample.json()["task"]["task_id"]

        runs = self.client.get(f"/api/workbench/tasks/{node_id}/runs")
        self.assertEqual(runs.status_code, 200, runs.text)
        payload = runs.json()
        self.assertEqual(payload["total"], 2)
        self.assertFalse(payload["has_more"])
        kinds = {item["task_id"]: item["run_kind"] for item in payload["items"]}
        self.assertEqual(kinds[production_id], "production")
        self.assertEqual(kinds[sample_id], "sample")
        self.assertIn(sample_id, {item["task_id"] for item in payload["items"]})

        first_page = self.client.get(
            f"/api/workbench/tasks/{node_id}/runs",
            params={"limit": 1, "offset": 0},
        ).json()
        self.assertEqual(len(first_page["items"]), 1)
        self.assertTrue(first_page["has_more"])
        second_page = self.client.get(
            f"/api/workbench/tasks/{node_id}/runs",
            params={"limit": 1, "offset": 1},
        ).json()
        self.assertEqual(len(second_page["items"]), 1)
        self.assertFalse(second_page["has_more"])

        sample_only = self.client.get(
            f"/api/workbench/tasks/{node_id}/runs",
            params={"kind": "sample"},
        ).json()
        self.assertEqual(sample_only["total"], 1)
        self.assertEqual(sample_only["items"][0]["task_id"], sample_id)
        queued_only = self.client.get(
            f"/api/workbench/tasks/{node_id}/runs",
            params={"state": "QUEUED"},
        ).json()
        self.assertEqual(
            [item["task_id"] for item in queued_only["items"]], [sample_id]
        )
        invalid = self.client.get(
            f"/api/workbench/tasks/{node_id}/runs",
            params={"state": "NOPE"},
        )
        self.assertEqual(invalid.status_code, 422)
        missing = self.client.get("/api/workbench/tasks/n-missing/runs")
        self.assertEqual(missing.status_code, 404)

        tree = self.client.get("/api/workbench/tree").json()["nodes"]
        task_node = next(item for item in tree if item["node_id"] == node_id)
        self.assertEqual(task_node["run_count"], 2)
        self.assertEqual(task_node["running_count"], 1)


    def test_task_detail_blocks_start_while_run_is_active(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        run_id = started.json()["task"]["task_id"]

        detail = self.client.get(f"/api/workbench/tasks/{node_id}").json()
        self.assertFalse(detail["actions"]["can_start"])
        self.assertIn(run_id, detail["actions"]["blocked_reason"])
        self.assertEqual(detail["latest_production_run"]["task_id"], run_id)

        self.store.update_task(run_id, state="FINISHED", outcome="COMPLETED")
        detail = self.client.get(f"/api/workbench/tasks/{node_id}").json()
        self.assertTrue(detail["actions"]["can_start"])
        self.assertIsNone(detail["actions"]["blocked_reason"])


    def test_task_detail_rejects_group_and_unknown_nodes(self) -> None:
        group_id, _ = self.create_task_node()
        group = self.client.get(f"/api/workbench/tasks/{group_id}")
        self.assertEqual(group.status_code, 404, group.text)
        self.assertEqual(group.json()["error"]["code"], "NOT_FOUND")
        missing = self.client.get("/api/workbench/tasks/n-missing")
        self.assertEqual(missing.status_code, 404, missing.text)

    def test_start_rejects_sample_url_outside_site(self) -> None:
        _, node_id = self.create_task_node(input_url="https://fixture.example/")
        started = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"sample_url": "https://outside.example/p1.html"},
        )
        self.assertEqual(started.status_code, 400, started.text)
        self.assertEqual(
            started.json()["error"]["code"], "SAMPLE_URL_OUTSIDE_SITE"
        )
        self.assertEqual(self.store.list_workbench_task_runs(), [])

    def test_start_rejects_sample_url_not_covered_by_rule(self) -> None:
        _, node_id = self.create_task_node(input_url="https://fixture.example/")
        started = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"sample_url": "https://fixture.example/not-a-product"},
        )
        self.assertEqual(started.status_code, 400, started.text)
        self.assertEqual(
            started.json()["error"]["code"], "SAMPLE_URL_NOT_PRODUCT"
        )
        self.assertEqual(self.store.list_workbench_task_runs(), [])

    def test_start_rejects_entry_not_covered_by_bound_rule(self) -> None:
        entry = "https://fixture.example/uncovered"
        _, node_id = self.create_task_node(input_url=entry)
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 400, started.text)
        self.assertEqual(started.json()["error"]["code"], "INVALID_RULE")
        self.assertIn(entry, started.json()["error"]["message"])
        self.assertEqual(self.store.list_workbench_task_runs(), [])

    def test_start_preserves_filtered_listing_when_paginating(self) -> None:
        origin = "http://fixture.example"
        entry = f"{origin}/list?brand=one&brand=two&p=2"
        text = RULE_TEMPLATE.replace("__BASE__", origin).replace(
            '  link_selector: "a.product"',
            f'''  sources:
    - type: listing
      url: "{entry}"
      product_link_selector: "a.product"
      advance: {{type: page_param, param: p, max_pages: 3}}''',
        )
        (self.rules_dir / "fixture.yaml").write_text(text, encoding="utf-8")
        requests: list[str] = []
        with fixture_server(proxy_origin=origin, requests=requests) as proxy:
            _, node_id = self.create_task_node(input_url=entry, proxy=proxy)
            started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
            self.assertEqual(started.status_code, 202, started.text)
            task_id = started.json()["task"]["task_id"]
            self.assertEqual(self.store.get_task(task_id).input.get("target_entry"), entry)
            worker = Worker(self.store, out_root=self.out_root, per_domain_rps=50)
            worker.run_once()
        self.assertEqual(
            {request for request in requests if request.startswith("/list")},
            {
                "/list?brand=one&brand=two&p=2",
                "/list?brand=one&brand=two&p=3",
                "/list?brand=one&brand=two&p=4",
            },
        )
        self.assertEqual(
            {item.url for item in self.store.items(task_id, "product") if item.state == "DONE"},
            {f"{origin}/p2.html", f"{origin}/p3.html"},
        )



    def seed_active_rule(self, site_key: str) -> None:
        rule_path = self.rules_dir / "fixture.yaml"
        digest = hashlib.sha256(rule_path.read_bytes()).hexdigest()
        now = utc_now()
        self.store.create_rule_version(
            RuleVersion(
                rule_id="fixture-local",
                rule_version="2026.11.21-1",
                sha256=digest,
                path=rule_path.name,
                status="active",
                activated_at=now,
                activated_by="test-fixture",
            )
        )
        self.store.upsert_site_rule(
            SiteRule(
                site_key=site_key,
                rule_id="fixture-local",
                rule_version="2026.11.21-1",
                sha256=digest,
                path=rule_path.name,
                updated_at=now,
            )
        )

    def seed_rule_version(self, version: str) -> tuple[str, str]:
        rule_path = self.rules_dir / f"fixture-{version}.yaml"
        rule_path.write_text(
            RULE_TEMPLATE.replace("__BASE__", "https://fixture.example").replace(
                '"2026.11.21-1"', f'"{version}"'
            ),
            encoding="utf-8",
        )
        digest = hashlib.sha256(rule_path.read_bytes()).hexdigest()
        self.store.create_rule_version(
            RuleVersion(
                rule_id="fixture-local",
                rule_version=version,
                sha256=digest,
                path=rule_path.name,
                status="candidate",
                created_at=utc_now(),
            )
        )
        return digest, rule_path.name

    def create_generic_task(self, request_id: str) -> str:
        created = self.client.post(
            "/api/tasks",
            json={
                "request_id": request_id,
                "rule_id": "fixture-local",
                "rule_version": "2026.11.21-1",
                "task_type": "product",
                "limits": {
                    "max_urls": 3,
                    "max_products": 2,
                    "max_seconds": 30,
                    "max_attempts": 1,
                },
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        return created.json()["task"]["task_id"]

    def export_manifest(self, response: Any) -> dict[str, Any]:
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            return json.loads(archive.read("export.json"))

    def write_cleanup_files(self, task_id: str) -> Path:
        run_dir = self.out_root / task_id
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "products.csv").write_text("title,price\nA,1\n", encoding="utf-8")
        (run_dir / "products.jsonl").write_text('{"title": "A"}\n', encoding="utf-8")
        (run_dir / "records.jsonl").write_text('{"title": "A"}\n', encoding="utf-8")
        (run_dir / "task-result.json").write_text(
            json.dumps({"task_id": task_id, "counts": {"valid_products": 1}}),
            encoding="utf-8",
        )
        (run_dir / "task-result.previous.json").write_text("{}", encoding="utf-8")
        (run_dir / "events.ndjson").write_text("{}\n", encoding="utf-8")
        (run_dir / "items.jsonl").write_text("{}\n", encoding="utf-8")
        (run_dir / "requests.ndjson").write_text("{}\n", encoding="utf-8")
        (run_dir / "task-progress.json").write_text("{}", encoding="utf-8")
        (run_dir / "unknown.txt").write_text("keep", encoding="utf-8")
        diagnostics = run_dir / "diagnostics"
        diagnostics.mkdir()
        (diagnostics / "failed.jsonl").write_text("{}\n", encoding="utf-8")
        export = run_dir / "export"
        export.mkdir()
        (export / "products.csv").write_text("title\nA\n", encoding="utf-8")
        return run_dir

    def test_create_tree_start_and_recent_contract(self) -> None:
        group_id, node_id = self.create_task_node()

        tree = self.client.get("/api/workbench/tree")
        self.assertEqual(tree.status_code, 200, tree.text)
        nodes = tree.json()["nodes"]
        self.assertEqual({node["node_type"] for node in nodes}, {"group", "task"})
        group = next(node for node in nodes if node["node_id"] == group_id)
        self.assertEqual(group["task_count"], 1)
        task_node = next(node for node in nodes if node["node_id"] == node_id)
        self.assertEqual(task_node["definition"]["site_key"], "fixture.example")
        self.assertIsNone(task_node["current_run"])

        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task = started.json()["task"]
        self.assertEqual(task["state"], "QUEUED")

        tree = self.client.get("/api/workbench/tree")
        task_node = next(
            node for node in tree.json()["nodes"] if node["node_id"] == node_id
        )
        self.assertEqual(task_node["current_run"]["task_id"], task["task_id"])

        recent = self.client.get("/api/workbench/recent")
        self.assertEqual(recent.status_code, 200, recent.text)
        self.assertEqual(
            recent.json()["counts"],
            {"recent": 1, "running": 0, "queued": 1, "removed": 0},
        )
        item = recent.json()["items"][0]
        self.assertEqual(item["task_id"], task["task_id"])
        self.assertEqual(item["definition_name"], "fixture.example")
        self.assertEqual(item["path"], "独立任务")
        self.assertFalse(item["can_dismiss"])

        blocked = self.client.post(
            f"/api/workbench/recent/{task['task_id']}/dismiss"
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["error"]["code"], "NON_TERMINAL_TASK")

        bulk_blocked = self.client.post(
            "/api/workbench/recent/dismiss",
            json={"task_ids": [task["task_id"]]},
        )
        self.assertEqual(bulk_blocked.status_code, 409)
        self.assertEqual(bulk_blocked.json()["error"]["code"], "NON_TERMINAL_TASK")

        self.store.update_task(
            task["task_id"], state="FINISHED", outcome="COMPLETED"
        )
        finished = self.client.get("/api/workbench/recent")
        self.assertTrue(finished.json()["items"][0]["can_dismiss"])
        missing = self.client.post(
            "/api/workbench/recent/dismiss",
            json={"task_ids": [task["task_id"], "missing-task"]},
        )
        self.assertEqual(missing.status_code, 404)
        kept = self.client.get("/api/workbench/recent").json()["items"]
        self.assertEqual([item["task_id"] for item in kept], [task["task_id"]])
        dismissed = self.client.post(
            "/api/workbench/recent/dismiss",
            json={"task_ids": [task["task_id"], task["task_id"]]},
        )
        self.assertEqual(dismissed.status_code, 200, dismissed.text)
        self.assertEqual(dismissed.json()["task_ids"], [task["task_id"]])
        self.assertEqual(
            self.client.get("/api/workbench/recent").json()["items"], []
        )
        removed = self.client.get("/api/workbench/recent?scope=removed")
        self.assertEqual(
            [item["task_id"] for item in removed.json()["items"]],
            [task["task_id"]],
        )
        self.assertEqual(
            removed.json()["counts"],
            {"recent": 0, "running": 0, "queued": 0, "removed": 1},
        )
        restored = self.client.post(
            f"/api/workbench/recent/{task['task_id']}/restore"
        )
        self.assertEqual(restored.status_code, 200, restored.text)
        self.assertEqual(
            self.client.get("/api/workbench/recent").json()["items"][0][
                "task_id"
            ],
            task["task_id"],
        )

        history = self.client.get(f"/api/tasks/{task['task_id']}/events/history")
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual(history.json()["items"], [])

    def test_recent_payload_includes_request_count_and_rate(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_finished_run(node_id)
        now = datetime.now(UTC)
        rows = [
            {
                "ts": (now - timedelta(seconds=seconds))
                .isoformat()
                .replace("+00:00", "Z"),
                "attempt": 1,
                "engine": "static",
                "status": 200,
                "url": f"https://fixture.example/p/{seconds}",
            }
            for seconds in (20, 10, 2)
        ]
        (self.out_root / task_id / "requests.ndjson").write_text(
            "\n".join(json.dumps(row) for row in rows) + "\n",
            encoding="utf-8",
        )

        item = self.client.get("/api/workbench/recent").json()["items"][0]
        requests = item["requests"]
        self.assertTrue(requests["available"])
        self.assertEqual(requests["total"], 3)
        self.assertIsNotNone(requests["last_request_at"])
        self.assertGreater(requests["recent_per_minute"], 0)

    def test_task_result_cache_keeps_only_list_fields_and_reloads_changed_file(
        self,
    ) -> None:
        task_id = "web-result-cache"
        run_dir = self.out_root / task_id
        run_dir.mkdir()
        result_path = run_dir / "task-result.json"
        result_path.write_text(
            json.dumps(
                {
                    "counts": {"valid_products": 1},
                    "pricing": {"rows": 5000},
                }
            ),
            encoding="utf-8",
        )
        _cached_task_result.cache_clear()

        first = _load_result(self.out_root, task_id)
        second = _load_result(self.out_root, task_id)

        self.assertEqual(first, {"counts": {"valid_products": 1}})
        self.assertEqual(second, first)
        self.assertGreaterEqual(_cached_task_result.cache_info().hits, 1)

        result_path.write_text(
            json.dumps(
                {
                    "counts": {"valid_products": 2},
                    "pricing": {"rows": 5000},
                    "note": "changed size invalidates the cache",
                }
            ),
            encoding="utf-8",
        )
        self.assertEqual(
            _load_result(self.out_root, task_id),
            {"counts": {"valid_products": 2}},
        )

    def test_can_continue_skips_item_queries_for_ineligible_runs(self) -> None:
        class NoItemCounts:
            def item_counts(self, *args: object, **kwargs: object) -> dict[str, int]:
                raise AssertionError("ineligible runs must not query task items")

        task = Task(
            task_id="web-no-continue",
            plan_id="fixture-local",
            plan_version="2026.11.28-1",
            task_type="product",
            state="FINISHED",
            outcome="COMPLETED",
            stop_reason="NATURAL_END",
        )

        result = _workbench_run_can_continue(NoItemCounts(), task, {})  # type: ignore[arg-type]

        self.assertFalse(result["can_continue"])
        self.assertFalse(result["cross_mode"])
        self.assertEqual(result["pending_products"], 0)
        self.assertEqual(result["pending_navigation"], 0)
        self.assertIsNone(result["continue_hint"])

    def test_start_keeps_task_rule_when_candidate_appears(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        self.attach_fixture_rule(
            node_id,
            version="2026.11.21-2",
            status="candidate",
            activate=False,
        )

        started = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"acknowledge_stale": True},
        )
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        task = self.store.get_task(task_id)
        assert task is not None
        self.assertEqual(task.plan_version, "2026.11.21-1")
        self.assertEqual(
            task.rule_path, str(self.rules_dir / definition.rule_path)
        )
        summary = self.client.get(f"/api/tasks/{task_id}").json()
        self.assertEqual(summary["rule"]["active_version"], "2026.11.21-1")
        self.assertFalse(summary["rule"]["stale"])
        self.assertEqual(summary["workbench"]["node_id"], node_id)
        self.assertFalse(summary["workbench"]["can_start"])
        self.assertIn("尚未结束", summary["workbench"]["blocked_reason"])

        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        finished = self.client.get(f"/api/tasks/{task_id}").json()
        self.assertTrue(finished["workbench"]["can_start"])
        self.assertIsNone(finished["workbench"]["blocked_reason"])
        self.assertEqual(
            finished["workbench"]["definition"]["rule_version"], "2026.11.21-1"
        )
        second = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"acknowledge_stale": True},
        )
        self.assertEqual(second.status_code, 202, second.text)
        second_task = self.store.get_task(second.json()["task"]["task_id"])
        assert second_task is not None
        self.assertEqual(second_task.plan_version, "2026.11.21-1")
        second_summary = self.client.get(
            f"/api/tasks/{second_task.task_id}"
        ).json()
        self.assertFalse(second_summary["rule"]["stale"])

    def test_start_preview_resolves_effective_target_without_rewriting_definition(self) -> None:
        group_id = self.create_group("有效目标")
        cases = (
            ("france.example", "FR", "FR", "fr-FR", "EUR", "country_default", "market_default"),
            ("belgium.example", "BE", "BE", None, "EUR", "country_default", "site"),
            ("unknown.example", "CH", None, None, None, "site", "site"),
        )
        for name, country, market, locale, currency, market_source, locale_source in cases:
            with self.subTest(country=country):
                created = self.client.post(
                    "/api/workbench/tasks",
                    json={
                        "name": name,
                        "input_url": f"https://{name}/",
                        "parent_id": group_id,
                        "task_type": "product",
                        "collection_mode": "sample",
                        "country": country,
                    },
                )
                self.assertEqual(created.status_code, 201, created.text)
                node_id = created.json()["node"]["node_id"]
                preview = self.client.get(
                    f"/api/workbench/tasks/{node_id}/start-preview"
                )
                self.assertEqual(preview.status_code, 200, preview.text)
                body = preview.json()
                self.assertEqual(body["market"], market)
                self.assertEqual(body["language"], locale)
                self.assertEqual(body["currency"], currency)
                self.assertEqual(body["effective_target"]["market"], market)
                self.assertEqual(body["effective_target"]["locale"], locale)
                self.assertEqual(body["effective_target"]["currency"], currency)
                self.assertEqual(body["effective_target"]["market_source"], market_source)
                self.assertEqual(body["effective_target"]["locale_source"], locale_source)
                self.assertEqual(
                    body["effective_target"]["market_by_site"],
                    market is None,
                )
                self.assertEqual(
                    body["effective_target"]["locale_by_site"],
                    locale is None,
                )
                self.assertEqual(body["definition"]["country"], country)
                self.assertIsNone(body["definition"]["market"])
                self.assertIsNone(body["definition"]["language"])
                stored = self.store.get_workbench_task_def(node_id)
                assert stored is not None
                self.assertIsNone(stored.market)
                self.assertIsNone(stored.language)

    def test_start_rejects_language_mismatch_before_enqueue(self) -> None:
        _, node_id = self.create_task_node()
        patched = self.client.patch(
            f"/api/workbench/tasks/{node_id}", json={"language": "fr-FR"}
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        preview = self.client.get(f"/api/workbench/tasks/{node_id}/start-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertFalse(preview.json()["can_start"])
        self.assertIn(
            "SITE_LANGUAGE_MISMATCH",
            {item["code"] for item in preview.json()["blockers"]},
        )
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 409, started.text)
        self.assertEqual(
            started.json()["error"]["code"], "SITE_LANGUAGE_MISMATCH"
        )
        self.assertIn("语言不匹配", started.json()["error"]["message"])
        self.assertIn("en-GB", started.json()["error"]["message"])
        self.assertIn("fr-FR", started.json()["error"]["message"])
        self.assertEqual(self.store.list_workbench_task_runs(), [])

    def test_start_rejects_currency_mismatch_before_enqueue(self) -> None:
        _, node_id = self.create_task_node(attach_rule=False)
        template = (self.rules_dir / "fixture.yaml").read_text(encoding="utf-8")
        self.attach_fixture_rule(
            node_id,
            rule_text=template.replace('currency: "GBP"', 'currency: "USD"'),
        )
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 409, started.text)
        self.assertEqual(
            started.json()["error"]["code"], "SITE_CURRENCY_MISMATCH"
        )
        self.assertIn("币种不匹配", started.json()["error"]["message"])
        self.assertIn("USD", started.json()["error"]["message"])
        self.assertIn("GBP", started.json()["error"]["message"])
        self.assertEqual(self.store.list_workbench_task_runs(), [])

    def test_start_accepts_primary_language_match_and_snapshots_run_target(self) -> None:
        _, node_id = self.create_task_node()
        patched = self.client.patch(
            f"/api/workbench/tasks/{node_id}", json={"language": "en"}
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        preview = self.client.get(f"/api/workbench/tasks/{node_id}/start-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertTrue(body["can_start"])
        self.assertEqual(body["market"], "GB")
        self.assertEqual(body["language"], "en")
        self.assertEqual(body["effective_target"]["locale_source"], "explicit")
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        task = self.store.get_task(task_id)
        assert task is not None
        self.assertEqual(task.market, "GB")
        self.assertEqual(task.input.get("market"), "GB")
        self.assertEqual(task.input.get("locale"), "en")
        connection = sqlite3.connect(self.db_path)
        try:
            row = connection.execute(
                "SELECT request_json FROM task_requests WHERE task_id = ?",
                (task_id,),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        request_payload = json.loads(str(row[0]))
        self.assertEqual(request_payload["market"], "GB")
        self.assertEqual(request_payload["locale"], "en")
        detail = self.client.get(f"/api/workbench/tasks/{node_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        detail_body = detail.json()
        self.assertEqual(detail_body["current_run"]["market"], "GB")
        self.assertEqual(detail_body["current_run"]["locale"], "en")
        self.assertEqual(detail_body["runs"][0]["market"], "GB")
        self.assertEqual(detail_body["runs"][0]["locale"], "en")
        recent = self.client.get("/api/workbench/recent").json()["items"]
        item = next(entry for entry in recent if entry["task_id"] == task_id)
        self.assertEqual(item["market"], "GB")
        self.assertEqual(item["locale"], "en")
        config = self.client.get(f"/api/workbench/runs/{task_id}/config")
        self.assertEqual(config.status_code, 200, config.text)
        self.assertEqual(config.json()["market"], "GB")
        self.assertEqual(config.json()["locale"], "en")

    def test_start_resolves_country_default_without_writing_task_fields(self) -> None:
        group_id = self.create_group("仅国家")
        created = self.client.post(
            "/api/workbench/tasks",
            json={
                "name": "country-only",
                "input_url": "https://fixture.example/",
                "parent_id": group_id,
                "task_type": "product",
                "collection_mode": "sample",
                "country": "GB",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        node_id = created.json()["node"]["node_id"]
        self.attach_fixture_rule(node_id)
        preview = self.client.get(f"/api/workbench/tasks/{node_id}/start-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(body["market"], "GB")
        self.assertEqual(body["language"], "en-GB")
        self.assertEqual(body["currency"], "GBP")
        self.assertEqual(
            body["effective_target"]["market_source"], "country_default"
        )
        self.assertEqual(
            body["effective_target"]["locale_source"], "market_default"
        )
        self.assertEqual(body["definition"]["country"], "GB")
        self.assertIsNone(body["definition"]["market"])
        self.assertIsNone(body["definition"]["language"])
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        task = self.store.get_task(task_id)
        assert task is not None
        self.assertEqual(task.market, "GB")
        self.assertEqual(task.input.get("market"), "GB")
        self.assertEqual(task.input.get("locale"), "en-GB")
        stored = self.store.get_workbench_task_def(node_id)
        assert stored is not None
        self.assertIsNone(stored.market)
        self.assertIsNone(stored.language)

    def test_task_rule_activate_rejects_language_mismatch(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        patched = self.client.patch(
            f"/api/workbench/tasks/{node_id}", json={"language": "fr-FR"}
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        version = "2026.12.21-1"
        self.attach_passed_candidate(
            node_id,
            version=version,
            build_id="build-activate-language",
            parent_version=definition.rule_version,
        )
        activated = self.client.post(
            f"/api/workbench/tasks/{node_id}/rule/activate",
            json={
                "request_id": "activate-language-mismatch",
                "rule_version": version,
                "expected_current_version": definition.rule_version,
            },
        )
        self.assertEqual(activated.status_code, 409, activated.text)
        self.assertEqual(
            activated.json()["error"]["code"], "SITE_LANGUAGE_MISMATCH"
        )
        self.assertEqual(activated.json()["error"]["details"]["rule_version"], version)
        current = self.store.get_workbench_task_def(node_id)
        assert current is not None
        self.assertEqual(current.rule_version, definition.rule_version)

    def test_feedback_rerun_rejects_changed_task_language_before_enqueue(self) -> None:
        node_id = self.create_task_node()[1]
        run_id = self.start_finished_run(node_id)
        created = self.client.post(
            f"/api/tasks/{run_id}/feedback",
            json={
                "request_id": "feedback-rerun-language",
                "category": "OTHER",
                "expectation": "language mismatch blocks rerun",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        feedback_id = created.json()["feedback"]["feedback_id"]
        self.store.update_feedback(feedback_id, status="AWAITING_RERUN")
        patched = self.client.patch(
            f"/api/workbench/tasks/{node_id}", json={"language": "fr-FR"}
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        before = len(self.store.list_workbench_task_runs())
        rerun = self.client.post(
            f"/api/feedback/{feedback_id}/rerun",
            json={"request_id": "rerun-language-mismatch"},
        )
        self.assertEqual(rerun.status_code, 409, rerun.text)
        self.assertEqual(
            rerun.json()["error"]["code"], "SITE_LANGUAGE_MISMATCH"
        )
        self.assertEqual(len(self.store.list_workbench_task_runs()), before)
        pending = self.store.get_feedback(feedback_id)
        assert pending is not None
        self.assertEqual(pending.status, "AWAITING_RERUN")
        self.assertIsNone(pending.rerun_task_id)

    def test_start_rejects_market_mismatch_before_enqueue(self) -> None:
        _, node_id = self.create_task_node()
        patched = self.client.patch(
            f"/api/workbench/tasks/{node_id}", json={"market": "US"}
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 409, started.text)
        self.assertEqual(
            started.json()["error"]["code"], "SITE_MARKET_MISMATCH"
        )
        self.assertIn("市场不匹配", started.json()["error"]["message"])
        self.assertEqual(self.store.list_workbench_task_runs(), [])

    def test_start_rejects_changed_rule_file_hash_before_enqueue(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        rule_path = self.rules_dir / definition.rule_path
        rule_path.write_text(
            rule_path.read_text(encoding="utf-8") + "\n# changed after binding\n",
            encoding="utf-8",
        )
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 409, started.text)
        self.assertEqual(started.json()["error"]["code"], "RULE_HASH_MISMATCH")
        self.assertIn("哈希与账本不一致", started.json()["error"]["message"])
        self.assertEqual(self.store.list_workbench_task_runs(), [])

    def test_start_rejects_changed_rule_version_before_enqueue(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        rule_path = self.rules_dir / definition.rule_path
        rule_path.write_text(
            rule_path.read_text(encoding="utf-8").replace(
                '"2026.11.21-1"', '"2026.11.21-9"'
            ),
            encoding="utf-8",
        )
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 409, started.text)
        self.assertEqual(
            started.json()["error"]["code"], "RULE_VERSION_MISMATCH"
        )
        self.assertIn("规则文件为", started.json()["error"]["message"])
        self.assertEqual(self.store.list_workbench_task_runs(), [])

    def test_clone_task_definition_can_copy_rule_version(self) -> None:
        _, node_id = self.create_task_node()
        source_rule = self.rules_dir / "fixture.yaml"
        source_text = source_rule.read_text(encoding="utf-8")

        preview = self.client.get(
            f"/api/workbench/tasks/{node_id}/clone-preview"
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertTrue(body["can_copy_rule"])
        self.assertFalse(body["can_copy_data"])
        self.assertEqual(body["default_name"], "fixture.example 副本")
        self.assertEqual(body["source_rule"]["rule_version"], "2026.11.21-1")

        cloned = self.client.post(
            f"/api/workbench/tasks/{node_id}/clone",
            json={"copy_rule": True},
        )
        self.assertEqual(cloned.status_code, 201, cloned.text)
        payload = cloned.json()
        self.assertIsNone(payload["run"])
        self.assertIn("-exp-", payload["definition"]["rule_version"])
        self.assertEqual(
            payload["definition"]["rule_version"], payload["rule"]["rule_version"]
        )
        self.assertEqual(payload["rule"]["status"], "active")
        self.assertEqual(source_rule.read_text(encoding="utf-8"), source_text)

        cloned_rule = self.rules_dir / payload["rule"]["path"]
        self.assertTrue(cloned_rule.is_file())
        rule = load_rule(cloned_rule)
        self.assertEqual(rule.rule_id, payload["definition"]["rule_id"])
        self.assertNotEqual(rule.rule_id, "fixture-local")
        self.assertEqual(rule.rule_version, payload["rule"]["rule_version"])
        self.assertEqual(rule.raw.get("status"), "candidate")
        ledger_version = self.store.get_rule_version(
            payload["definition"]["rule_id"], payload["rule"]["rule_version"]
        )
        self.assertIsNotNone(ledger_version)
        self.assertEqual(ledger_version.status, "active")
        self.assertEqual(ledger_version.parent_version, "2026.11.21-1")
        self.assertEqual(ledger_version.path, payload["rule"]["path"])

        tree = self.client.get("/api/workbench/tree").json()["nodes"]
        source_node = next(item for item in tree if item["node_id"] == node_id)
        clone_node = next(
            item for item in tree if item["node_id"] == payload["node"]["node_id"]
        )
        self.assertEqual(clone_node["parent_id"], source_node["parent_id"])
        self.assertEqual(clone_node["definition"]["site_key"], "fixture.example")
        self.assertIn("克隆自", clone_node["definition"]["note"])
        self.assertIsNone(clone_node["current_run"])

        rules = self.client.get("/api/rules").json()["items"]
        versions = {
            item["rule_version"]
            for item in rules
            if item["rule_id"] == payload["definition"]["rule_id"]
        }
        self.assertIn(payload["rule"]["rule_version"], versions)


    def test_clone_blocks_data_without_terminal_run(self) -> None:
        _, node_id = self.create_task_node()
        preview = self.client.get(
            f"/api/workbench/tasks/{node_id}/clone-preview"
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertFalse(preview.json()["can_copy_data"])
        self.assertTrue(preview.json()["data_blockers"])

        blocked = self.client.post(
            f"/api/workbench/tasks/{node_id}/clone",
            json={"copy_data": True},
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(
            blocked.json()["error"]["code"], "CLONE_DATA_UNAVAILABLE"
        )
        self.assertEqual(
            self.client.get("/api/workbench/tree").json()["nodes"][0][
                "node_type"
            ],
            "group",
        )

    def test_cleanup_preview_and_purge_run_removes_data(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        run_dir = self.out_root / task_id
        run_dir.mkdir()
        (run_dir / "products.csv").write_text("a,b\n1,2\n", encoding="utf-8")

        preview = self.client.get(f"/api/tasks/{task_id}/cleanup-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertTrue(preview.json()["can_purge"])
        self.assertEqual(preview.json()["files"], 1)
        self.assertGreater(preview.json()["bytes"], 0)

        purged = self.client.post(f"/api/tasks/{task_id}/purge")
        self.assertEqual(purged.status_code, 200, purged.text)
        self.assertTrue(purged.json()["purged"])
        self.assertFalse(run_dir.exists())
        self.assertEqual(self.client.get(f"/api/tasks/{task_id}").status_code, 404)
        self.assertEqual(self.client.get("/api/workbench/recent").json()["items"], [])

        tree = self.client.get("/api/workbench/tree").json()["nodes"]
        node = next(item for item in tree if item["node_id"] == node_id)
        self.assertIsNone(node["current_run"])

    def test_cleanup_blocks_active_run_and_feedback_without_confirmation(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]

        preview = self.client.get(f"/api/tasks/{task_id}/cleanup-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertFalse(preview.json()["can_purge"])
        blocked = self.client.post(f"/api/tasks/{task_id}/purge")
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["error"]["code"], "CLEANUP_BLOCKED")
        self.assertIsNotNone(self.store.get_task(task_id))

        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        created = self.client.post(
            f"/api/tasks/{task_id}/feedback",
            json={
                "request_id": "req-cleanup-feedback",
                "category": "DESCRIPTION",
                "samples": ["https://fixture.example/product/1"],
                "expectation": "描述应包含规格块",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        feedback_id = created.json()["feedback"]["feedback_id"]
        referenced = self.client.post(f"/api/tasks/{task_id}/purge")
        self.assertEqual(referenced.status_code, 409)
        self.assertEqual(referenced.json()["error"]["code"], "CLEANUP_REFERENCED")

        purged = self.client.post(
            f"/api/tasks/{task_id}/purge",
            json={"purge_feedback": True},
        )
        self.assertEqual(purged.status_code, 200, purged.text)
        self.assertEqual(
            self.client.get(f"/api/feedback/{feedback_id}").status_code, 404
        )


    def test_delete_task_definition_can_keep_or_purge_runs(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        run_dir = self.out_root / task_id
        run_dir.mkdir()
        (run_dir / "products.csv").write_text("a,b\n1,2\n", encoding="utf-8")

        preview = self.client.get(
            f"/api/workbench/nodes/{node_id}/cleanup-preview"
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual(preview.json()["run_count"], 1)
        self.assertTrue(preview.json()["can_delete"])

        deleted = self.client.post(
            f"/api/workbench/nodes/{node_id}/delete",
            json={"purge_runs": True},
        )
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertTrue(deleted.json()["deleted"])
        self.assertFalse(run_dir.exists())
        self.assertIsNone(self.store.get_task(task_id))
        tree = self.client.get("/api/workbench/tree").json()["nodes"]
        self.assertNotIn(node_id, {item["node_id"] for item in tree})

    def test_delete_task_definition_without_purge_keeps_runs(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")

        deleted = self.client.post(
            f"/api/workbench/nodes/{node_id}/delete",
            json={"purge_runs": False},
        )
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertIsNotNone(self.store.get_task(task_id))
        recent = self.client.get("/api/workbench/recent").json()["items"]
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["task_id"], task_id)
        self.assertIsNone(recent[0]["definition_name"])

    def test_cleanup_levels_keep_summary_and_remove_selected_files(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        run_dir = self.write_cleanup_files(task_id)

        preview = self.client.get(f"/api/tasks/{task_id}/cleanup-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        levels = {item["level"]: item for item in body["levels"]}
        self.assertEqual(
            set(levels), {"details", "results_only", "results", "delete_run"}
        )
        self.assertTrue(levels["details"]["available"])
        self.assertGreater(levels["details"]["frees_bytes"], 0)
        self.assertGreater(body["bytes_by_category"]["results"], 0)
        self.assertGreater(body["bytes_by_category"]["summary"], 0)
        self.assertIn("other", body["bytes_by_category"])

        details = self.client.post(
            f"/api/tasks/{task_id}/cleanup",
            json={"level": "details", "request_id": "cleanup-details-1"},
        )
        self.assertEqual(details.status_code, 200, details.text)
        self.assertTrue(details.json()["cleaned"])
        for name in (
            "products.jsonl",
            "events.ndjson",
            "items.jsonl",
            "requests.ndjson",
            "task-progress.json",
        ):
            self.assertFalse((run_dir / name).exists(), name)
        for name in (
            "products.csv",
            "records.jsonl",
            "task-result.json",
            "task-result.previous.json",
            "unknown.txt",
        ):
            self.assertTrue((run_dir / name).exists(), name)
        self.assertTrue((run_dir / "diagnostics" / "failed.jsonl").exists())
        self.assertTrue((run_dir / "export" / "products.csv").exists())
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        self.assertIsNotNone(task.details_cleared_at)
        self.assertIsNone(task.results_cleared_at)
        audit = self.store.get_data_cleanup_by_request("cleanup-details-1")
        self.assertIsNotNone(audit)
        self.assertEqual(audit["status"], "DONE")
        self.assertEqual(audit["task_ids"], [task_id])

        duplicate = self.client.post(
            f"/api/tasks/{task_id}/cleanup",
            json={"level": "details", "request_id": "cleanup-details-1"},
        )
        self.assertEqual(duplicate.status_code, 200, duplicate.text)
        self.assertTrue(duplicate.json()["duplicate"])

        results = self.client.post(
            f"/api/tasks/{task_id}/cleanup",
            json={
                "level": "results",
                "accept_unrecoverable": True,
                "request_id": "cleanup-results-1",
            },
        )
        self.assertEqual(results.status_code, 200, results.text)
        for name in ("products.csv", "records.jsonl"):
            self.assertFalse((run_dir / name).exists(), name)
        self.assertFalse((run_dir / "diagnostics").exists())
        self.assertFalse((run_dir / "export").exists())
        self.assertTrue((run_dir / "task-result.json").exists())
        self.assertTrue((run_dir / "task-result.previous.json").exists())
        self.assertTrue((run_dir / "unknown.txt").exists())
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        self.assertIsNotNone(task.details_cleared_at)
        self.assertIsNotNone(task.results_cleared_at)
        audit = self.store.get_data_cleanup_by_request("cleanup-results-1")
        self.assertIsNotNone(audit)
        self.assertEqual(audit["status"], "DONE")

    def test_cleanup_components_preview_and_data_components(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        run_dir = self.write_cleanup_files(task_id)
        cache = run_dir / "adapter-browser-profile" / "Cache"
        cache.mkdir(parents=True)
        (cache / "data_0").write_text("cache", encoding="utf-8")

        preview = self.client.get(f"/api/workbench/nodes/{node_id}/cleanup-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        components = {item["id"]: item for item in body["components"]}
        for component_id in (
            "process.logs",
            "process.products",
            "process.requests",
            "process.progress",
            "process.cache",
            "results.csv",
            "results.records",
            "results.export",
            "results.diagnostics",
            "summary.current",
        ):
            self.assertIn(component_id, components)
            self.assertGreater(components[component_id]["bytes"], 0, component_id)
        self.assertIn("rule_files", components)
        self.assertIn("build_workspace", components)
        self.assertGreater(components["process.cache"]["bytes"], 0)
        self.assertEqual(components["process.cache"]["space_class"], "large")

        cleaned = self.client.post(
            f"/api/workbench/nodes/{node_id}/cleanup",
            json={
                "components": ["results.export", "results.diagnostics"],
                "preset": "custom",
                "accept_unrecoverable": True,
                "request_id": "cleanup-components-export",
            },
        )
        self.assertEqual(cleaned.status_code, 200, cleaned.text)
        self.assertTrue(cleaned.json()["cleaned"])
        self.assertFalse((run_dir / "export").exists())
        self.assertFalse((run_dir / "diagnostics").exists())
        for name in ("products.csv", "records.jsonl", "task-result.json", "events.ndjson"):
            self.assertTrue((run_dir / name).exists(), name)
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        self.assertIsNone(task.results_cleared_at)
        self.assertIn("results.export", task.cleared_components)
        audit = self.store.get_data_cleanup_by_request("cleanup-components-export")
        self.assertIsNotNone(audit)
        self.assertEqual(audit["level"], "custom")
        self.assertIn("results.export", audit["components"])

        cleaned = self.client.post(
            f"/api/workbench/nodes/{node_id}/cleanup",
            json={
                "components": ["results.csv", "results.records"],
                "preset": "custom",
                "accept_unrecoverable": True,
                "request_id": "cleanup-components-results",
            },
        )
        self.assertEqual(cleaned.status_code, 200, cleaned.text)
        self.assertFalse((run_dir / "products.csv").exists())
        self.assertFalse((run_dir / "records.jsonl").exists())
        self.assertTrue((run_dir / "products.jsonl").exists())
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        self.assertIsNotNone(task.results_cleared_at)
        self.assertIn("results.csv", task.cleared_components)


    def test_cleanup_delete_runs_keeps_task_node(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        run_dir = self.write_cleanup_files(task_id)

        preview = self.client.get(f"/api/workbench/nodes/{node_id}/cleanup-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        levels = {item["level"]: item for item in preview.json()["levels"]}
        self.assertIn("delete_runs", levels)
        self.assertTrue(levels["delete_runs"]["available"])

        deleted = self.client.post(
            f"/api/workbench/nodes/{node_id}/cleanup",
            json={
                "level": "delete_runs",
                "disposition": "purge",
                "accept_unrecoverable": True,
                "request_id": "cleanup-delete-runs-1",
            },
        )
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertTrue(deleted.json()["deleted"])
        self.assertFalse(run_dir.exists())
        self.assertIsNone(self.store.get_task(task_id))
        self.assertIsNotNone(self.store.get_workbench_node(node_id))
        audit = self.store.get_data_cleanup_by_request("cleanup-delete-runs-1")
        self.assertIsNotNone(audit)
        self.assertEqual(audit["level"], "delete_runs")

    def test_cleanup_build_workspace_component(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        definition = self.store.get_workbench_task_def(node_id)
        self.assertIsNotNone(definition)
        self.store.create_build(
            BuildRecord(
                build_id="build-cleanup-workspace",
                site_key=definition.site_key,
                state="FINISHED",
                outcome="succeeded",
                rule_id=definition.rule_id,
                rule_version=definition.rule_version,
            )
        )
        workspace = self.out_root / "builds" / "build-cleanup-workspace"
        workspace.mkdir(parents=True)
        (workspace / "validation.db").write_text("db", encoding="utf-8")

        preview = self.client.get(
            f"/api/workbench/nodes/{node_id}/cleanup-preview"
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        components = {
            item["id"]: item for item in preview.json()["components"]
        }
        self.assertTrue(components["build_workspace"]["available"])
        self.assertGreater(components["build_workspace"]["bytes"], 0)

        cleaned = self.client.post(
            f"/api/workbench/nodes/{node_id}/cleanup",
            json={
                "components": ["build_workspace"],
                "accept_build_loss": True,
                "request_id": "cleanup-build-workspace-1",
            },
        )
        self.assertEqual(cleaned.status_code, 200, cleaned.text)
        self.assertTrue(cleaned.json()["cleaned"])
        self.assertFalse(workspace.exists())
        self.assertIsNotNone(self.store.get_build("build-cleanup-workspace"))

    def test_cleanup_components_results_only_blocks_continue(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(
            task_id,
            state="FINISHED",
            outcome="PARTIAL",
            stop_reason="BUDGET_EXHAUSTED",
        )
        self.store.add_item(
            WorkItem(
                task_id=task_id,
                item_id="cleanup-components-pending",
                item_type="product",
                url="https://fixture.example/product/3",
                normalized_url="https://fixture.example/product/3",
                stage="product",
                state="PENDING",
            )
        )
        self.write_cleanup_files(task_id)

        preview = self.client.get(f"/api/tasks/{task_id}/cleanup-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertTrue(preview.json()["can_continue"])
        blocked = self.client.post(
            f"/api/tasks/{task_id}/cleanup",
            json={
                "components": ["results.csv"],
                "accept_unrecoverable": True,
                "request_id": "cleanup-components-continue-1",
            },
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(
            blocked.json()["error"]["code"], "CLEANUP_CONFIRMATION_REQUIRED"
        )
        self.assertIn(
            "accept_no_continue", blocked.json()["error"]["details"]["requires"]
        )

        cleaned = self.client.post(
            f"/api/tasks/{task_id}/cleanup",
            json={
                "components": ["results.csv"],
                "accept_unrecoverable": True,
                "accept_no_continue": True,
                "request_id": "cleanup-components-continue-1",
            },
        )
        self.assertEqual(cleaned.status_code, 200, cleaned.text)
        self.assertFalse((self.out_root / task_id / "products.csv").exists())
        self.assertTrue((self.out_root / task_id / "products.jsonl").exists())
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        self.assertIsNotNone(task.results_cleared_at)
        preview = self.client.get(f"/api/tasks/{task_id}/cleanup-preview")
        self.assertFalse(preview.json()["can_continue"])

    def test_cleanup_task_remove_task_keeps_runs(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        run_dir = self.write_cleanup_files(task_id)

        preview = self.client.get(
            f"/api/workbench/nodes/{node_id}/cleanup-preview"
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        levels = {item["level"]: item for item in body["levels"]}
        self.assertEqual(
            set(levels),
            {"details", "results_only", "results", "delete_runs", "remove_task", "delete_task"},
        )
        self.assertIn("confirm_name", levels["remove_task"]["requires"])

        blocked = self.client.post(
            f"/api/workbench/nodes/{node_id}/cleanup",
            json={"level": "remove_task", "request_id": "cleanup-remove-1"},
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(
            blocked.json()["error"]["code"], "CLEANUP_CONFIRMATION_REQUIRED"
        )

        removed = self.client.post(
            f"/api/workbench/nodes/{node_id}/cleanup",
            json={
                "level": "remove_task",
                "confirm_name": body["name"],
                "request_id": "cleanup-remove-1",
            },
        )
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertTrue(removed.json()["deleted"])
        self.assertIsNone(self.store.get_workbench_node(node_id))
        self.assertIsNotNone(self.store.get_task(task_id))
        self.assertTrue(run_dir.exists())
        recent = self.client.get("/api/workbench/recent").json()["items"]
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["task_id"], task_id)
        self.assertIsNone(recent[0]["definition_name"])



    def test_cleanup_group_preview_aggregates_nested_tasks(self) -> None:
        group_id, nodes = self.create_group_tree()
        first = self.start_finished_run(nodes[0])
        second = self.start_finished_run(nodes[1])

        preview = self.client.get(
            f"/api/workbench/nodes/{group_id}/cleanup-preview"
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(body["target_type"], "group")
        self.assertEqual(body["task_count"], 2)
        self.assertEqual(body["run_count"], 2)
        self.assertEqual(set(body["task_ids"]), {first, second})
        self.assertEqual(len(body["node_ids"]), 2)
        self.assertEqual(
            {run["node_name"] for run in body["runs"]},
            {"fixture-copy", "fixture.example"},
        )
        self.assertGreater(body["bytes"], 0)
        levels = {item["level"]: item for item in body["levels"]}
        self.assertEqual(
            set(levels), {"details", "results_only", "results", "delete_runs", "remove_task", "delete_task"}
        )
        self.assertTrue(all(item["available"] for item in levels.values()))

        task_preview = self.client.get(
            f"/api/workbench/nodes/{nodes[0]}/cleanup-preview"
        )
        self.assertEqual(task_preview.status_code, 200, task_preview.text)
        self.assertEqual(task_preview.json()["target_type"], "task")
        self.assertEqual(task_preview.json()["run_count"], 1)

    def test_cleanup_group_blocks_when_any_run_is_active(self) -> None:
        group_id, nodes = self.create_group_tree()
        self.start_finished_run(nodes[0])
        started = self.client.post(f"/api/workbench/tasks/{nodes[1]}/start")
        self.assertEqual(started.status_code, 202, started.text)
        active_id = started.json()["task"]["task_id"]

        preview = self.client.get(
            f"/api/workbench/nodes/{group_id}/cleanup-preview"
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        levels = {
            item["level"]: item for item in preview.json()["levels"]
        }
        for option in levels.values():
            self.assertFalse(option["available"])
            self.assertTrue(
                any(
                    active_id in blocker for blocker in option["blockers"]
                ),
                option,
            )

        blocked = self.client.post(
            f"/api/workbench/nodes/{group_id}/cleanup",
            json={"level": "details", "request_id": "cleanup-group-active"},
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["error"]["code"], "CLEANUP_BLOCKED")

    def test_cleanup_group_details_and_results_cover_all_runs(self) -> None:
        group_id, nodes = self.create_group_tree()
        first = self.start_finished_run(nodes[0])
        second = self.start_finished_run(nodes[1])
        run_dirs = [self.out_root / first, self.out_root / second]

        details = self.client.post(
            f"/api/workbench/nodes/{group_id}/cleanup",
            json={"level": "details", "request_id": "cleanup-group-details"},
        )
        self.assertEqual(details.status_code, 200, details.text)
        self.assertTrue(details.json()["cleaned"])
        for run_dir in run_dirs:
            for name in (
                "products.jsonl",
                "events.ndjson",
                "items.jsonl",
                "requests.ndjson",
                "task-progress.json",
            ):
                self.assertFalse((run_dir / name).exists(), name)
            for name in (
                "products.csv",
                "records.jsonl",
                "task-result.json",
                "task-result.previous.json",
            ):
                self.assertTrue((run_dir / name).exists(), name)
        for task_id in (first, second):
            task = self.store.get_task(task_id)
            self.assertIsNotNone(task)
            self.assertIsNotNone(task.details_cleared_at)
            self.assertIsNone(task.results_cleared_at)
        audit = self.store.get_data_cleanup_by_request("cleanup-group-details")
        self.assertIsNotNone(audit)
        self.assertEqual(audit["target_type"], "group")
        self.assertEqual(set(audit["task_ids"]), {first, second})
        self.assertEqual(audit["summary"]["task_count"], 2)

        duplicate = self.client.post(
            f"/api/workbench/nodes/{group_id}/cleanup",
            json={"level": "details", "request_id": "cleanup-group-details"},
        )
        self.assertEqual(duplicate.status_code, 200, duplicate.text)
        self.assertTrue(duplicate.json()["duplicate"])

        results = self.client.post(
            f"/api/workbench/nodes/{group_id}/cleanup",
            json={
                "level": "results",
                "accept_unrecoverable": True,
                "request_id": "cleanup-group-results",
            },
        )
        self.assertEqual(results.status_code, 200, results.text)
        for run_dir in run_dirs:
            self.assertFalse((run_dir / "products.csv").exists())
            self.assertFalse((run_dir / "records.jsonl").exists())
            self.assertFalse((run_dir / "diagnostics").exists())
            self.assertFalse((run_dir / "export").exists())
            self.assertTrue((run_dir / "task-result.json").exists())
        for task_id in (first, second):
            task = self.store.get_task(task_id)
            self.assertIsNotNone(task)
            self.assertIsNotNone(task.results_cleared_at)

    def test_cleanup_group_remove_task_keeps_runs_and_group(self) -> None:
        group_id, nodes = self.create_group_tree()
        first = self.start_finished_run(nodes[0])
        second = self.start_finished_run(nodes[1])
        run_dirs = [self.out_root / first, self.out_root / second]

        preview = self.client.get(
            f"/api/workbench/nodes/{group_id}/cleanup-preview"
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        name = preview.json()["name"]
        blocked = self.client.post(
            f"/api/workbench/nodes/{group_id}/cleanup",
            json={"level": "remove_task", "request_id": "cleanup-group-remove"},
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(
            blocked.json()["error"]["code"], "CLEANUP_CONFIRMATION_REQUIRED"
        )

        removed = self.client.post(
            f"/api/workbench/nodes/{group_id}/cleanup",
            json={
                "level": "remove_task",
                "confirm_name": name,
                "request_id": "cleanup-group-remove",
            },
        )
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertTrue(removed.json()["deleted"])
        self.assertEqual(set(removed.json()["node_ids"]), set(nodes))
        self.assertIsNotNone(self.store.get_workbench_node(group_id))
        for node_id in nodes:
            self.assertIsNone(self.store.get_workbench_node(node_id))
        for task_id in (first, second):
            self.assertIsNotNone(self.store.get_task(task_id))
        for run_dir in run_dirs:
            self.assertTrue(run_dir.exists())
        recent = self.client.get("/api/workbench/recent").json()["items"]
        self.assertEqual({item["task_id"] for item in recent}, {first, second})
        self.assertTrue(
            all(item["definition_name"] is None for item in recent)
        )


    def test_cleanup_group_empty_has_no_available_level(self) -> None:
        group_id = self.create_group("空目录")
        preview = self.client.get(
            f"/api/workbench/nodes/{group_id}/cleanup-preview"
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(body["target_type"], "group")
        self.assertEqual(body["task_count"], 0)
        self.assertEqual(body["run_count"], 0)
        self.assertIn("目录下没有任务", body["blockers"])
        self.assertTrue(
            all(not item["available"] for item in body["levels"])
        )
        blocked = self.client.post(
            f"/api/workbench/nodes/{group_id}/cleanup",
            json={"level": "details", "request_id": "cleanup-group-empty"},
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["error"]["code"], "CLEANUP_BLOCKED")

    def test_cleanup_group_reports_partial_when_files_remain(self) -> None:
        group_id, nodes = self.create_group_tree()
        task_id = self.start_finished_run(nodes[0])
        with patch(
            "ecom_crawler.web.cleanup_api.remove_task_files",
            return_value={
                "bytes": 3,
                "files": 1,
                "residual_paths": ["products.csv"],
                "errors": ["locked"],
            },
        ):
            response = self.client.post(
                f"/api/workbench/nodes/{group_id}/cleanup",
                json={
                    "level": "details",
                    "request_id": "cleanup-group-partial",
                },
            )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "CLEANUP_FILES")
        audit = self.store.get_data_cleanup_by_request("cleanup-group-partial")
        self.assertIsNotNone(audit)
        self.assertEqual(audit["status"], "PARTIAL")
        self.assertIn(task_id, audit["residual_paths"][0])
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        self.assertIsNone(task.details_cleared_at)


    def test_cleanup_blocks_active_build_reference(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        created = self.client.post(
            f"/api/tasks/{task_id}/feedback",
            json={
                "request_id": "req-cleanup-active-build",
                "category": "DESCRIPTION",
                "samples": ["https://fixture.example/product/1"],
                "expectation": "描述应包含规格块",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        feedback_id = created.json()["feedback"]["feedback_id"]
        self.store.create_build(
            BuildRecord(
                build_id="build-active-cleanup",
                site_key="fixture.example",
                state="RUNNING",
                feedback_id=feedback_id,
            )
        )

        preview = self.client.get(f"/api/tasks/{task_id}/cleanup-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(
            [item["build_id"] for item in body["active_builds"]],
            ["build-active-cleanup"],
        )
        self.assertFalse(body["can_purge"])
        levels = {item["level"]: item for item in body["levels"]}
        self.assertFalse(levels["results"]["available"])
        self.assertFalse(levels["delete_run"]["available"])

        blocked = self.client.post(
            f"/api/tasks/{task_id}/cleanup",
            json={
                "level": "delete_run",
                "accept_unrecoverable": True,
                "purge_feedback": True,
                "request_id": "cleanup-active-build-1",
            },
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["error"]["code"], "CLEANUP_BLOCKED")
        self.assertIsNotNone(self.store.get_task(task_id))

        task_preview = self.client.get(
            f"/api/workbench/nodes/{node_id}/cleanup-preview"
        )
        self.assertEqual(task_preview.status_code, 200, task_preview.text)
        removed = self.client.post(
            f"/api/workbench/nodes/{node_id}/cleanup",
            json={
                "level": "remove_task",
                "confirm_name": task_preview.json()["name"],
                "request_id": "cleanup-active-build-2",
            },
        )
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertIsNone(self.store.get_workbench_node(node_id))
        self.assertIsNotNone(self.store.get_task(task_id))

    def test_cleanup_details_requires_no_continue_confirmation(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(
            task_id,
            state="FINISHED",
            outcome="PARTIAL",
            stop_reason="BUDGET_EXHAUSTED",
        )
        self.store.add_item(
            WorkItem(
                task_id=task_id,
                item_id="cleanup-pending-1",
                item_type="product",
                url="https://fixture.example/product/2",
                normalized_url="https://fixture.example/product/2",
                stage="product",
                state="PENDING",
            )
        )
        self.write_cleanup_files(task_id)

        preview = self.client.get(f"/api/tasks/{task_id}/cleanup-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertTrue(body["can_continue"])
        details = next(
            item for item in body["levels"] if item["level"] == "details"
        )
        self.assertIn("accept_no_continue", details["requires"])

        blocked = self.client.post(
            f"/api/tasks/{task_id}/cleanup",
            json={"level": "details", "request_id": "cleanup-continue-1"},
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(
            blocked.json()["error"]["code"], "CLEANUP_CONFIRMATION_REQUIRED"
        )

        cleaned = self.client.post(
            f"/api/tasks/{task_id}/cleanup",
            json={
                "level": "details",
                "accept_no_continue": True,
                "request_id": "cleanup-continue-1",
            },
        )
        self.assertEqual(cleaned.status_code, 200, cleaned.text)
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        self.assertIsNotNone(task.details_cleared_at)
        detail = self.client.get(f"/api/tasks/{task_id}").json()
        self.assertFalse(detail["can_continue"])

    def test_cleanup_run_trash_restore_keeps_results_and_feedback(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_finished_run(node_id)
        created = self.client.post(
            f"/api/tasks/{task_id}/feedback",
            json={
                "request_id": "req-trash-feedback",
                "category": "DESCRIPTION",
                "samples": ["https://fixture.example/product/1"],
                "expectation": "描述应包含规格块",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        feedback_id = created.json()["feedback"]["feedback_id"]
        run_dir = self.out_root / task_id
        self.assertTrue((run_dir / "events.ndjson").exists())
        self.assertTrue((run_dir / "products.csv").exists())

        trashed = self.client.post(
            f"/api/tasks/{task_id}/cleanup",
            json={
                "level": "delete_run",
                "disposition": "trash",
                "accept_trash": True,
                "request_id": "trash-run-1",
            },
        )
        self.assertEqual(trashed.status_code, 200, trashed.text)
        body = trashed.json()
        self.assertEqual(body["disposition"], "trash")
        self.assertGreater(body["bytes"], 0)
        self.assertGreater(body["trash_bytes"], 0)
        audit = self.store.get_data_cleanup_by_request("trash-run-1")
        self.assertEqual(audit["trash_ids"], [body["trash_id"]])
        self.assertFalse(run_dir.exists())
        trash_dir = self.out_root / "_trash" / body["trash_id"] / task_id
        self.assertTrue((trash_dir / "products.csv").exists())
        self.assertTrue((trash_dir / "task-result.json").exists())
        self.assertFalse((trash_dir / "events.ndjson").exists())
        self.assertEqual(self.client.get(f"/api/tasks/{task_id}").status_code, 404)
        self.assertEqual(
            self.client.get(f"/api/feedback/{feedback_id}").status_code, 404
        )

        listing = self.client.get("/api/trash")
        self.assertEqual(listing.status_code, 200, listing.text)
        items = listing.json()["items"]
        self.assertTrue(any(item["trash_id"] == body["trash_id"] for item in items))

        restored = self.client.post(f"/api/trash/{body['trash_id']}/restore")
        self.assertEqual(restored.status_code, 200, restored.text)
        detail = self.client.get(f"/api/tasks/{task_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertIsNotNone(self.store.get_task(task_id).details_cleared_at)
        self.assertEqual(
            self.client.get(f"/api/feedback/{feedback_id}").status_code, 200
        )
        self.assertTrue((run_dir / "products.csv").exists())
        self.assertFalse((run_dir / "events.ndjson").exists())
        self.assertFalse(trash_dir.exists())

    def test_cleanup_task_trash_restore_restores_node_runs_and_feedback(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_finished_run(node_id)
        created = self.client.post(
            f"/api/tasks/{task_id}/feedback",
            json={
                "request_id": "req-trash-task-feedback",
                "category": "DESCRIPTION",
                "samples": ["https://fixture.example/product/1"],
                "expectation": "描述应包含规格块",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        feedback_id = created.json()["feedback"]["feedback_id"]

        trashed = self.client.post(
            f"/api/workbench/nodes/{node_id}/cleanup",
            json={
                "level": "delete_task",
                "disposition": "trash",
                "accept_trash": True,
                "request_id": "trash-task-1",
            },
        )
        self.assertEqual(trashed.status_code, 200, trashed.text)
        body = trashed.json()
        self.assertEqual(body["disposition"], "trash")
        self.assertEqual(len(body["trash_ids"]), 1)
        self.assertEqual(self.client.get(f"/api/tasks/{task_id}").status_code, 404)
        self.assertNotIn(
            node_id,
            [node["node_id"] for node in self.client.get("/api/workbench/tree").json()["nodes"]],
        )

        restored = self.client.post(f"/api/trash/{body['trash_ids'][0]}/restore")
        self.assertEqual(restored.status_code, 200, restored.text)
        self.assertEqual(self.client.get(f"/api/tasks/{task_id}").status_code, 200)
        self.assertEqual(
            self.client.get(f"/api/feedback/{feedback_id}").status_code, 200
        )
        tree = self.client.get("/api/workbench/tree").json()["nodes"]
        self.assertIn(node_id, [node["node_id"] for node in tree])
        self.assertTrue((self.out_root / task_id / "products.csv").exists())

    def test_cleanup_remove_task_trash_restore_keeps_runs(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_finished_run(node_id)

        trashed = self.client.post(
            f"/api/workbench/nodes/{node_id}/cleanup",
            json={
                "level": "remove_task",
                "disposition": "trash",
                "accept_trash": True,
                "request_id": "trash-task-config-1",
            },
        )
        self.assertEqual(trashed.status_code, 200, trashed.text)
        body = trashed.json()
        self.assertEqual(body["trash_bytes"], 0)
        self.assertEqual(self.client.get(f"/api/tasks/{task_id}").status_code, 200)

        restored = self.client.post(f"/api/trash/{body['trash_ids'][0]}/restore")
        self.assertEqual(restored.status_code, 200, restored.text)
        tree = self.client.get("/api/workbench/tree").json()["nodes"]
        self.assertIn(node_id, [node["node_id"] for node in tree])
        self.assertEqual(self.client.get(f"/api/tasks/{task_id}").status_code, 200)

    def test_trash_purge_settings_and_expiry(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_finished_run(node_id)
        trashed = self.client.post(
            f"/api/tasks/{task_id}/cleanup",
            json={
                "level": "delete_run",
                "disposition": "trash",
                "accept_trash": True,
                "request_id": "trash-expiry-1",
            },
        )
        self.assertEqual(trashed.status_code, 200, trashed.text)
        trash_id = trashed.json()["trash_id"]

        summary = self.client.get("/api/trash/summary")
        self.assertEqual(summary.status_code, 200, summary.text)
        self.assertGreaterEqual(summary.json()["items"], 1)
        saved = self.client.put(
            "/api/trash/settings",
            json={"retention_days": 1, "quota_bytes": 1},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertTrue(saved.json()["quota_exceeded"])
        self.assertEqual(saved.json()["settings"]["retention_days"], 1)

        with self.store._connect() as connection:
            connection.execute(
                "UPDATE trash_items SET expires_at = '2000-01-01T00:00:00+00:00' "
                "WHERE trash_id = ?",
                (trash_id,),
            )
            connection.commit()
        listing = self.client.get("/api/trash")
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertFalse(
            any(item["trash_id"] == trash_id for item in listing.json()["items"])
        )
        self.assertFalse((self.out_root / "_trash" / trash_id).exists())

    def test_cleanup_trash_requires_accept_trash(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_finished_run(node_id)
        blocked = self.client.post(
            f"/api/tasks/{task_id}/cleanup",
            json={
                "level": "delete_run",
                "disposition": "trash",
                "request_id": "trash-confirm-1",
            },
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(
            blocked.json()["error"]["code"], "CLEANUP_CONFIRMATION_REQUIRED"
        )
        self.assertIn(
            "accept_trash", blocked.json()["error"]["details"]["requires"]
        )

    def test_cleanup_trash_is_idempotent_by_request_id(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_finished_run(node_id)
        payload = {
            "level": "delete_run",
            "disposition": "trash",
            "accept_trash": True,
            "request_id": "trash-idempotent-1",
        }
        first = self.client.post(f"/api/tasks/{task_id}/cleanup", json=payload)
        self.assertEqual(first.status_code, 200, first.text)
        second = self.client.post(f"/api/tasks/{task_id}/cleanup", json=payload)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertTrue(second.json()["duplicate"])
        with self.store._connect() as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM trash_items WHERE request_id = ?",
                ("trash-idempotent-1:" + task_id,),
            ).fetchone()[0]
        self.assertEqual(count, 1)

    def test_cleanup_group_trash_restores_all_task_nodes(self) -> None:
        group_id, node_ids = self.create_group_tree()
        task_ids = [self.start_finished_run(node_id) for node_id in node_ids]
        trashed = self.client.post(
            f"/api/workbench/nodes/{group_id}/cleanup",
            json={
                "level": "delete_task",
                "disposition": "trash",
                "accept_trash": True,
                "request_id": "trash-group-1",
            },
        )
        self.assertEqual(trashed.status_code, 200, trashed.text)
        body = trashed.json()
        self.assertEqual(len(body["trash_ids"]), 2)
        tree = self.client.get("/api/workbench/tree").json()["nodes"]
        self.assertIn(group_id, [node["node_id"] for node in tree])
        self.assertFalse(
            any(node_id in [node["node_id"] for node in tree] for node_id in node_ids)
        )
        for task_id in task_ids:
            self.assertEqual(self.client.get(f"/api/tasks/{task_id}").status_code, 404)

        for trash_id in body["trash_ids"]:
            restored = self.client.post(f"/api/trash/{trash_id}/restore")
            self.assertEqual(restored.status_code, 200, restored.text)
        for node_id in node_ids:
            self.assertIn(
                node_id,
                [node["node_id"] for node in self.client.get("/api/workbench/tree").json()["nodes"]],
            )
        for task_id in task_ids:
            self.assertEqual(self.client.get(f"/api/tasks/{task_id}").status_code, 200)

    def test_cleanup_trash_restore_conflict_reports_name(self) -> None:
        _, node_id = self.create_task_node()
        self.start_finished_run(node_id)
        group_id = self.client.get("/api/workbench/tree").json()["nodes"][0]["node_id"]
        trashed = self.client.post(
            f"/api/workbench/nodes/{node_id}/cleanup",
            json={
                "level": "remove_task",
                "disposition": "trash",
                "accept_trash": True,
                "request_id": "trash-conflict-1",
            },
        )
        self.assertEqual(trashed.status_code, 200, trashed.text)
        trash_id = trashed.json()["trash_ids"][0]
        duplicate = self.client.post(
            "/api/workbench/tasks",
            json={
                "name": "fixture.example",
                "input_url": "https://fixture.example/",
                "parent_id": group_id,
                "task_type": "product",
                "collection_mode": "formal",
                "country": "GB",
                "language": "en-GB",
                "market": "GB",
                "category": "toy",
                "limits": {
                    "max_urls": 10,
                    "max_products": 3,
                    "max_seconds": 60,
                    "max_attempts": 1,
                },
            },
        )
        self.assertEqual(duplicate.status_code, 201, duplicate.text)
        restored = self.client.post(f"/api/trash/{trash_id}/restore")
        self.assertEqual(restored.status_code, 409, restored.text)
        self.assertIn("同一目录下已有", restored.text)

    def test_trash_preparing_and_orphan_dirs_are_reconciled(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_finished_run(node_id)
        item = self.store.create_trash_item(
            request_id="preparing-run-1",
            kind="run",
            label="preparing",
            payload=self.store.build_run_trash_payload(task_id),
            files_path=None,
            bytes_count=0,
            process_bytes=0,
            expires_at="2030-01-01T00:00:00+00:00",
        )
        orphan = self.out_root / "_trash" / "orphan-test" / "cache.bin"
        orphan.parent.mkdir(parents=True)
        orphan.write_bytes(b"x")

        _reconcile_trash(self.store, self.out_root, self.rules_dir)

        current = self.store.get_trash_item(item["trash_id"])
        self.assertIsNotNone(current)
        self.assertEqual(current["status"], "PURGED")
        self.assertIsNotNone(self.store.get_task(task_id))
        self.assertFalse(orphan.parent.exists())
        self.assertTrue(
            (self.out_root / "_trash" / "_orphan" / "orphan-test").is_dir()
        )

    def test_bulk_run_cleanup_preview_and_trash(self) -> None:
        _, node_id = self.create_task_node()
        first = self.start_finished_run(node_id)
        second = self.start_finished_run(node_id)
        preview = self.client.post(
            "/api/tasks/bulk/cleanup-preview",
            json={"task_ids": [first, second]},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(body["target_type"], "runs")
        self.assertEqual(body["run_count"], 2)
        self.assertGreater(body["bytes"], 0)
        delete = next(
            item for item in body["levels"] if item["level"] == "delete_run"
        )
        self.assertTrue(delete["available"])
        self.assertIn("accept_trash", delete["requires_trash"])

        cleaned = self.client.post(
            "/api/tasks/bulk/cleanup",
            json={
                "task_ids": [first, second],
                "level": "delete_run",
                "disposition": "trash",
                "accept_trash": True,
                "request_id": "bulk-runs-trash-1",
            },
        )
        self.assertEqual(cleaned.status_code, 200, cleaned.text)
        result = cleaned.json()
        self.assertEqual(len(result["results"]), 2)
        self.assertEqual(len(result["trash_ids"]), 2)
        for task_id in (first, second):
            self.assertEqual(self.client.get(f"/api/tasks/{task_id}").status_code, 404)
        for trash_id in result["trash_ids"]:
            restored = self.client.post(f"/api/trash/{trash_id}/restore")
            self.assertEqual(restored.status_code, 200, restored.text)

    def test_bulk_run_cleanup_blocks_mixed_states(self) -> None:
        _, node_id = self.create_task_node()
        finished = self.start_finished_run(node_id)
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        active = started.json()["task"]["task_id"]
        preview = self.client.post(
            "/api/tasks/bulk/cleanup-preview",
            json={"task_ids": [finished, active]},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        delete = next(
            item for item in preview.json()["levels"] if item["level"] == "delete_run"
        )
        self.assertFalse(delete["available"])
        blocked = self.client.post(
            "/api/tasks/bulk/cleanup",
            json={
                "task_ids": [finished, active],
                "level": "delete_run",
                "disposition": "trash",
                "accept_trash": True,
                "request_id": "bulk-runs-blocked-1",
            },
        )
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(blocked.json()["error"]["code"], "CLEANUP_BLOCKED")

    def test_bulk_task_cleanup_trash_restores_nodes(self) -> None:
        group_id, node_ids = self.create_group_tree()
        for node_id in node_ids:
            self.start_finished_run(node_id)
        preview = self.client.post(
            "/api/workbench/bulk/cleanup-preview",
            json={"node_ids": node_ids},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(body["target_type"], "tasks")
        self.assertEqual(len(body["node_ids"]), 2)
        delete = next(
            item for item in body["levels"] if item["level"] == "delete_task"
        )
        self.assertTrue(delete["available"])
        self.assertIn("accept_trash", delete["requires_trash"])

        cleaned = self.client.post(
            "/api/workbench/bulk/cleanup",
            json={
                "node_ids": node_ids,
                "level": "delete_task",
                "disposition": "trash",
                "accept_trash": True,
                "request_id": "bulk-tasks-trash-1",
            },
        )
        self.assertEqual(cleaned.status_code, 200, cleaned.text)
        result = cleaned.json()
        self.assertEqual(len(result["trash_ids"]), 2)
        tree = self.client.get("/api/workbench/tree").json()["nodes"]
        self.assertIn(group_id, [node["node_id"] for node in tree])
        self.assertFalse(
            any(node_id in [node["node_id"] for node in tree] for node_id in node_ids)
        )
        for trash_id in result["trash_ids"]:
            restored = self.client.post(f"/api/trash/{trash_id}/restore")
            self.assertEqual(restored.status_code, 200, restored.text)
        tree = self.client.get("/api/workbench/tree").json()["nodes"]
        for node_id in node_ids:
            self.assertIn(node_id, [node["node_id"] for node in tree])

    def test_event_history_pages_and_totals(self) -> None:
        task_id = self.create_generic_task("req-log-pages")
        run_dir = self.out_root / task_id
        run_dir.mkdir(parents=True, exist_ok=True)
        path = run_dir / "events.ndjson"
        events = [
            {
                "ts": f"2026-11-27T10:00:0{index}Z",
                "event": "item_finished",
                "state": "DONE",
                "index": index,
            }
            for index in range(1, 6)
        ]
        path.write_text(
            "\n".join(json.dumps(event) for event in events) + "\n",
            encoding="utf-8",
        )

        tail = self.client.get(
            f"/api/tasks/{task_id}/events/history?limit=2"
        ).json()
        self.assertEqual(tail["total"], 5)
        self.assertEqual([item["seq"] for item in tail["items"]], [4, 5])
        self.assertTrue(tail["has_more"])
        self.assertEqual(tail["oldest_seq"], 4)
        self.assertEqual(tail["newest_seq"], 5)

        legacy = self.client.get(
            f"/api/tasks/{task_id}/events/history?tail=2"
        ).json()
        self.assertEqual([item["seq"] for item in legacy["items"]], [4, 5])

        conflict = self.client.get(
            f"/api/tasks/{task_id}/events/history?before=4&after=2"
        )
        self.assertEqual(conflict.status_code, 400)
        self.assertEqual(conflict.json()["error"]["code"], "BAD_REQUEST")

        older = self.client.get(
            f"/api/tasks/{task_id}/events/history?before=4&limit=2"
        ).json()
        self.assertEqual([item["seq"] for item in older["items"]], [2, 3])
        self.assertTrue(older["has_more"])

        first = self.client.get(
            f"/api/tasks/{task_id}/events/history?before=2&limit=2"
        ).json()
        self.assertEqual([item["seq"] for item in first["items"]], [1])
        self.assertFalse(first["has_more"])

        after = self.client.get(
            f"/api/tasks/{task_id}/events/history?after=2&limit=2"
        ).json()
        self.assertEqual([item["seq"] for item in after["items"]], [3, 4])
        self.assertTrue(after["has_more"])

        after_last = self.client.get(
            f"/api/tasks/{task_id}/events/history?after=5"
        ).json()
        self.assertEqual(after_last["items"], [])
        self.assertEqual(after_last["total"], 5)
        self.assertFalse(after_last["has_more"])

        with path.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(
                    {"ts": "2026-11-27T10:00:06Z", "event": "item_finished"}
                )
                + "\n"
            )
            handle.write(
                json.dumps(
                    {"ts": "2026-11-27T10:00:07Z", "event": "task_finished"}
                )
                + "\n"
            )
        refreshed = self.client.get(
            f"/api/tasks/{task_id}/events/history?limit=2"
        ).json()
        self.assertEqual(refreshed["total"], 7)
        self.assertEqual([item["seq"] for item in refreshed["items"]], [6, 7])

    def test_event_stream_after_cursor_replays_and_ends(self) -> None:
        task_id = self.create_generic_task("req-log-stream")
        run_dir = self.out_root / task_id
        run_dir.mkdir(parents=True, exist_ok=True)
        path = run_dir / "events.ndjson"
        path.write_text(
            "\n".join(
                json.dumps(
                    {
                        "ts": f"2026-11-27T10:00:0{index}Z",
                        "event": "item_finished",
                        "index": index,
                    }
                )
                for index in range(1, 6)
            )
            + "\n",
            encoding="utf-8",
        )
        cancelled = self.client.post(f"/api/tasks/{task_id}/cancel")
        self.assertEqual(cancelled.status_code, 202, cancelled.text)

        lines: list[str] = []
        with self.client.stream(
            "GET", f"/api/tasks/{task_id}/events?after=2"
        ) as response:
            self.assertEqual(response.status_code, 200)
            for line in response.iter_lines():
                lines.append(line)
                if line == "event: end":
                    break
        text = "\n".join(lines)
        self.assertIn("id: 3", text)
        self.assertIn("id: 4", text)
        self.assertIn("id: 5", text)
        self.assertNotIn("id: 1", text)
        self.assertNotIn("id: 2", text)
        self.assertIn("event: end", text)

        replay_lines: list[str] = []
        with self.client.stream(
            "GET",
            f"/api/tasks/{task_id}/events",
            headers={**CLIENT_HEADERS, "Last-Event-ID": "2"},
        ) as response:
            for line in response.iter_lines():
                replay_lines.append(line)
                if line == "event: end":
                    break
        replay_text = "\n".join(replay_lines)
        self.assertIn("id: 3", replay_text)
        self.assertIn("id: 5", replay_text)
        self.assertNotIn("id: 1", replay_text)
        self.assertNotIn("id: 2", replay_text)

    def test_rename_move_and_dissolve_nodes(self) -> None:
        group_id, node_id = self.create_task_node()
        child = self.client.post(
            "/api/workbench/groups",
            json={"name": "子目录", "parent_id": group_id},
        )
        self.assertEqual(child.status_code, 201, child.text)
        child_id = child.json()["node"]["node_id"]

        renamed = self.client.patch(
            f"/api/workbench/nodes/{node_id}", json={"name": "重命名任务"}
        )
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(renamed.json()["node"]["name"], "重命名任务")

        blank = self.client.patch(
            f"/api/workbench/nodes/{node_id}", json={"name": "   "}
        )
        self.assertEqual(blank.status_code, 422)

        moved = self.client.post(
            f"/api/workbench/nodes/{node_id}/move",
            json={"parent_id": child_id},
        )
        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual(moved.json()["node"]["parent_id"], child_id)

        cycle = self.client.post(
            f"/api/workbench/nodes/{group_id}/move",
            json={"parent_id": child_id},
        )
        self.assertEqual(cycle.status_code, 409)
        self.assertEqual(cycle.json()["error"]["code"], "INVALID_MOVE")

        invalid_parent = self.client.post(
            f"/api/workbench/nodes/{child_id}/move",
            json={"parent_id": node_id},
        )
        self.assertEqual(invalid_parent.status_code, 409)

        dissolved = self.client.delete(f"/api/workbench/groups/{child_id}")
        self.assertEqual(dissolved.status_code, 200, dissolved.text)
        self.assertEqual(dissolved.json()["moved"], 1)

        nodes = self.client.get("/api/workbench/tree").json()["nodes"]
        by_id = {node["node_id"]: node for node in nodes}
        self.assertNotIn(child_id, by_id)
        self.assertEqual(by_id[node_id]["parent_id"], group_id)

        not_a_group = self.client.delete(f"/api/workbench/groups/{node_id}")
        self.assertEqual(not_a_group.status_code, 409)

    def test_move_before_sibling_orders_nodes(self) -> None:
        group_ids = []
        for name in ("A", "B", "C"):
            created = self.client.post("/api/workbench/groups", json={"name": name})
            self.assertEqual(created.status_code, 201, created.text)
            group_ids.append(created.json()["node"]["node_id"])
        moved = self.client.post(
            f"/api/workbench/nodes/{group_ids[2]}/move",
            json={"parent_id": None, "before_node_id": group_ids[0]},
        )
        self.assertEqual(moved.status_code, 200, moved.text)
        roots = [
            node["node_id"]
            for node in self.client.get("/api/workbench/tree").json()["nodes"]
            if node["parent_id"] is None
        ]
        self.assertEqual(roots[:3], [group_ids[2], group_ids[0], group_ids[1]])
        both = self.client.post(
            f"/api/workbench/nodes/{group_ids[2]}/move",
            json={
                "parent_id": None,
                "after_node_id": group_ids[0],
                "before_node_id": group_ids[1],
            },
        )
        self.assertEqual(both.status_code, 409)

    def test_update_task_definition_rejects_bad_rule(self) -> None:
        _, node_id = self.create_task_node()
        updated = self.client.patch(
            f"/api/workbench/tasks/{node_id}",
            json={
                "collection_mode": "formal",
                "country": "FR",
                "language": "fr",
                "market": "FR",
                "category": "textile",
                "limits": {
                    "max_urls": 30,
                    "max_products": 10,
                    "max_seconds": 90,
                    "max_attempts": 3,
                },
                "note": "定向修复：补 options 和价格 fallback",
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        definition = updated.json()["definition"]
        self.assertEqual(definition["market"], "FR")
        self.assertEqual(definition["category"], "textile")
        self.assertEqual(definition["limits"]["max_urls"], 30)
        self.assertEqual(
            definition["note"], "定向修复：补 options 和价格 fallback"
        )

        missing_rule = self.client.patch(
            f"/api/workbench/tasks/{node_id}",
            json={"rule_version": "2099.01.01-1"},
        )
        self.assertEqual(missing_rule.status_code, 422)
        self.assertEqual(missing_rule.json()["error"]["code"], "INVALID_RULE")

        switched = self.client.patch(
            f"/api/workbench/tasks/{node_id}",
            json={"task_type": "discovery"},
        )
        self.assertEqual(switched.status_code, 409, switched.text)
        self.assertEqual(
            switched.json()["error"]["code"], "INVALID_TASK_TYPE"
        )

    def test_update_task_allows_name_url_and_parent_before_rule(self) -> None:
        _, node_id = self.create_task_node(attach_rule=False)
        new_group = self.create_group("新目录")

        updated = self.client.patch(
            f"/api/workbench/tasks/{node_id}",
            json={
                "name": "新站点",
                "input_url": "https://new.example/shop/",
                "parent_id": new_group,
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        body = updated.json()
        self.assertTrue(body["url_changed"])
        self.assertEqual(body["node"]["name"], "新站点")
        self.assertEqual(body["node"]["parent_id"], new_group)
        definition = body["definition"]
        self.assertEqual(definition["input_url"], "https://new.example/shop/")
        self.assertEqual(definition["domain"], "new.example")
        self.assertEqual(definition["site_key"], "new.example")

        tree = {
            node["node_id"]: node
            for node in self.client.get("/api/workbench/tree").json()["nodes"]
        }
        self.assertEqual(tree[node_id]["name"], "新站点")
        self.assertEqual(tree[node_id]["parent_id"], new_group)

    def test_update_task_locks_url_after_rule_or_successful_build(self) -> None:
        _, node_id = self.create_task_node()
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None

        locked = self.client.patch(
            f"/api/workbench/tasks/{node_id}",
            json={"input_url": "https://other.example/"},
        )
        self.assertEqual(locked.status_code, 409, locked.text)
        self.assertEqual(locked.json()["error"]["code"], "URL_LOCKED")

        renamed = self.client.patch(
            f"/api/workbench/tasks/{node_id}",
            json={"name": "规则任务", "input_url": definition.input_url},
        )
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(renamed.json()["node"]["name"], "规则任务")

        _, candidate_node = self.create_task_node(
            attach_rule=False, input_url="https://candidate.example/"
        )
        candidate_definition = self.store.get_workbench_task_def(candidate_node)
        assert candidate_definition is not None
        self.store.create_build(
            BuildRecord(
                build_id="build-url-candidate",
                site_key=candidate_definition.site_key,
                origin_task_id=candidate_node,
                state="FINISHED",
                outcome="succeeded",
                created_at="2026-12-01T00:00:00Z",
            )
        )
        self.store.create_build(
            BuildRecord(
                build_id="build-url-later-failure",
                site_key=candidate_definition.site_key,
                origin_task_id=candidate_node,
                state="FINISHED",
                outcome="failed",
                created_at="2026-12-02T00:00:00Z",
            )
        )
        candidate_locked = self.client.patch(
            f"/api/workbench/tasks/{candidate_node}",
            json={"input_url": "https://fixed.example/"},
        )
        self.assertEqual(candidate_locked.status_code, 409, candidate_locked.text)
        self.assertEqual(candidate_locked.json()["error"]["code"], "URL_LOCKED")
        tree = {
            node["node_id"]: node
            for node in self.client.get("/api/workbench/tree").json()["nodes"]
        }
        self.assertIn("候选", tree[candidate_node]["url_lock_reason"])
        self.assertEqual(tree[candidate_node]["build"]["build_id"], "build-url-later-failure")

    def test_update_task_allows_url_after_failed_build_and_hides_old_build(self) -> None:
        _, node_id = self.create_task_node(
            attach_rule=False, input_url="https://typo.example/"
        )
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        self.store.create_build(
            BuildRecord(
                build_id="build-url-failed",
                site_key=definition.site_key,
                origin_task_id=node_id,
                state="FINISHED",
                outcome="failed",
            )
        )
        tree_before = {
            node["node_id"]: node
            for node in self.client.get("/api/workbench/tree").json()["nodes"]
        }
        self.assertEqual(
            tree_before[node_id]["build"]["build_id"], "build-url-failed"
        )

        fixed = self.client.patch(
            f"/api/workbench/tasks/{node_id}",
            json={"input_url": "https://fixed.example/"},
        )
        self.assertEqual(fixed.status_code, 200, fixed.text)
        self.assertTrue(fixed.json()["url_changed"])
        tree_after = {
            node["node_id"]: node
            for node in self.client.get("/api/workbench/tree").json()["nodes"]
        }
        self.assertIsNone(tree_after[node_id].get("build"))






    def test_create_pending_task_without_rule_or_group(self) -> None:
        created = self.client.post(
            "/api/workbench/tasks",
            json={
                "name": "unknown.example",
                "input_url": "https://unknown.example/",
                "collection_mode": "sample",
                "country": "ES",
                "language": "es",
                "market": "ES",
                "category": "sports",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        node_id = created.json()["node"]["node_id"]
        definition = self.store.get_workbench_task_def(node_id)
        self.assertIsNotNone(definition)
        self.assertEqual(definition.rule_id, f"task-{node_id}")
        self.assertEqual(definition.rule_version, "")
        self.assertEqual(definition.rule_path, "")
        self.assertIn("待接入", definition.note or "")
        self.assertEqual(definition.limits["max_products"], 20)
        self.assertEqual(definition.limits["max_seconds"], 180)
        self.assertEqual(definition.limits["max_urls"], 100)

        detail = self.client.get(f"/api/workbench/tasks/{node_id}").json()
        self.assertTrue(detail["actions"]["needs_onboarding"])
        self.assertTrue(detail["actions"]["can_start"])

        tree = self.client.get("/api/workbench/tree").json()
        node = next(item for item in tree["nodes"] if item["node_id"] == node_id)
        self.assertTrue(node["definition"]["rule_id"].startswith("task-"))

    def test_create_formal_task_has_no_default_limits(self) -> None:
        created = self.client.post(
            "/api/workbench/tasks",
            json={
                "name": "production.example",
                "input_url": "https://production.example/",
                "collection_mode": "formal",
                "country": "FR",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        definition = self.store.get_workbench_task_def(
            created.json()["node"]["node_id"]
        )
        assert definition is not None
        self.assertIsNone(definition.limits["max_urls"])
        self.assertIsNone(definition.limits["max_products"])
        self.assertIsNone(definition.limits["max_seconds"])








    def test_attach_existing_run_creates_or_reuses_definition(self) -> None:
        group = self.client.post(
            "/api/workbench/groups", json={"name": "历史运行"}
        )
        self.assertEqual(group.status_code, 201, group.text)
        group_id = group.json()["node"]["node_id"]
        task_id = self.create_generic_task("attach-run")
        self.store.update_task(
            task_id, site_key="Fixture", domain_key="www.fixture.example"
        )

        attached = self.client.post(
            f"/api/workbench/runs/{task_id}/attach",
            json={"parent_id": group_id, "name": "历史 fixture"},
        )
        self.assertEqual(attached.status_code, 200, attached.text)
        body = attached.json()
        self.assertTrue(body["created"])
        self.assertTrue(body["attached"])
        node_id = body["node_id"]

        tree = self.client.get("/api/workbench/tree").json()["nodes"]
        node = next(item for item in tree if item["node_id"] == node_id)
        self.assertEqual(node["name"], "历史 fixture")
        self.assertEqual(node["definition"]["site_key"], "fixture.example")
        self.assertEqual(node["definition"]["domain"], "fixture.example")
        self.assertEqual(node["current_run"]["task_id"], task_id)

        again = self.client.post(
            f"/api/workbench/runs/{task_id}/attach",
            json={"parent_id": group_id},
        )
        self.assertEqual(again.status_code, 200, again.text)
        self.assertEqual(again.json()["node_id"], node_id)
        self.assertFalse(again.json()["created"])
        self.assertFalse(again.json()["attached"])

    def test_attach_unassigned_runs_creates_default_and_reuses_definitions(self) -> None:
        first_id = self.create_generic_task("default-attach-1")
        second_id = self.create_generic_task("default-attach-2")
        for task_id in (first_id, second_id):
            self.store.update_task(
                task_id, site_key="fixture.example", domain_key="www.fixture.example"
            )

        before = self.client.get(
            "/api/workbench/recent", params={"scope": "recent", "limit": 10}
        )
        self.assertEqual(before.status_code, 200, before.text)
        self.assertEqual(before.json()["unassigned_total"], 2)

        attached = self.client.post("/api/workbench/defaults/attach-unassigned")
        self.assertEqual(attached.status_code, 200, attached.text)
        body = attached.json()
        self.assertEqual(body["processed"], 2)
        self.assertEqual(len(body["attached"]), 2)
        self.assertEqual(body["skipped"], [])
        self.assertEqual(body["default_group"]["name"], "Default")
        self.assertTrue(body["default_group"]["created"])
        node_ids = {item["node_id"] for item in body["attached"]}
        self.assertEqual(len(node_ids), 1)
        self.assertEqual(
            sum(1 for item in body["attached"] if item["created"]),
            1,
        )

        tree = self.client.get("/api/workbench/tree").json()["nodes"]
        default = next(
            node
            for node in tree
            if node["node_id"] == body["default_group"]["node_id"]
        )
        self.assertEqual(default["node_type"], "group")
        self.assertEqual(default["task_count"], 1)
        children = [node for node in tree if node["parent_id"] == default["node_id"]]
        self.assertEqual(len(children), 1)
        self.assertEqual(children[0]["node_id"], next(iter(node_ids)))

        after = self.client.get(
            "/api/workbench/recent", params={"scope": "recent", "limit": 10}
        )
        self.assertEqual(after.json()["unassigned_total"], 0)
        self.assertTrue(
            all(item["node_id"] for item in after.json()["items"])
        )
        again = self.client.post("/api/workbench/defaults/attach-unassigned")
        self.assertEqual(again.status_code, 200, again.text)
        self.assertEqual(again.json()["processed"], 0)
        self.assertEqual(
            again.json()["default_group"]["node_id"],
            body["default_group"]["node_id"],
        )

    def test_attach_unassigned_skips_rule_mismatch(self) -> None:
        first_id = self.create_generic_task("default-attach-skip-1")
        second_id = self.create_generic_task("default-attach-skip-2")
        for index, task_id in enumerate((first_id, second_id)):
            self.store.update_task(
                task_id,
                site_key=f"other{index}.example",
                domain_key=f"other{index}.example",
            )

        response = self.client.post("/api/workbench/defaults/attach-unassigned")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["processed"], 2)
        self.assertEqual(body["attached"], [])
        self.assertEqual(len(body["skipped"]), 2)
        self.assertEqual(
            {item["code"] for item in body["skipped"]},
            {"RULE_SITE_MISMATCH"},
        )

        remaining = self.client.get(
            "/api/workbench/recent", params={"scope": "recent", "limit": 10}
        )
        self.assertEqual(remaining.json()["unassigned_total"], 2)

    def test_duplicate_site_is_an_independent_task(self) -> None:
        _, node_id = self.create_task_node()
        created = self.client.post(
            "/api/workbench/tasks",
            json={
                "name": "fixture-copy",
                "input_url": "https://fixture.example/",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        self.assertNotEqual(created.json()["node"]["node_id"], node_id)
        self.assertEqual(len(self.store.list_workbench_task_defs()), 2)
        second = self.store.get_workbench_task_def(
            created.json()["node"]["node_id"]
        )
        first = self.store.get_workbench_task_def(node_id)
        self.assertIsNotNone(second)
        self.assertIsNotNone(first)
        assert second is not None and first is not None
        self.assertNotEqual(second.rule_id, first.rule_id)

        bad_parent = self.client.post(
            "/api/workbench/groups",
            json={"name": "无效父级", "parent_id": "missing"},
        )
        self.assertEqual(bad_parent.status_code, 404)

    def test_tree_exposes_task_and_active_rule_versions(self) -> None:
        _, node_id = self.create_task_node()

        tree = self.client.get("/api/workbench/tree")
        self.assertEqual(tree.status_code, 200, tree.text)
        node = next(
            item for item in tree.json()["nodes"] if item["node_id"] == node_id
        )
        self.assertEqual(node["active_rule_version"], "2026.11.21-1")
        self.assertEqual(node["rule_kind"], "build")
        self.assertFalse(node["needs_update"])
        self.assertFalse(node["result_stale"])

        task_id = self.start_finished_run(node_id)
        candidate = self.attach_passed_candidate(
            node_id,
            version="2026.11.29-1",
            build_id="build-tree-candidate",
        )
        candidate_path = candidate.path
        tree = self.client.get("/api/workbench/tree")
        node = next(
            item for item in tree.json()["nodes"] if item["node_id"] == node_id
        )
        self.assertTrue(node["needs_update"])
        self.assertFalse(node["result_stale"])
        self.assertEqual(node["current_run"]["task_id"], task_id)

        self.store.update_workbench_task(
            node_id,
            utc_now(),
            rule_version="2026.11.29-1",
            rule_path=candidate_path,
        )
        tree = self.client.get("/api/workbench/tree")
        node = next(
            item for item in tree.json()["nodes"] if item["node_id"] == node_id
        )
        self.assertTrue(node["result_stale"])




    def test_workbench_task_export_rejects_sample_only_task(self) -> None:
        _, node_id = self.create_task_node()
        sample = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"sample_url": "https://fixture.example/p1.html"},
        )
        self.assertEqual(sample.status_code, 202, sample.text)
        sample_id = sample.json()["task"]["task_id"]
        self.store.update_task(sample_id, state="FINISHED", outcome="COMPLETED")
        self.write_cleanup_files(sample_id)

        exported = self.client.get(f"/api/workbench/tasks/{node_id}/export")
        self.assertEqual(exported.status_code, 409, exported.text)
        error = exported.json()["error"]
        self.assertEqual(error["code"], "TASK_EXPORT_NOT_READY")
        self.assertEqual(error["details"]["validity"], "EMPTY")
        self.assertIsNone(error["details"]["export_run_id"])
        explicit = self.client.get(
            f"/api/workbench/tasks/{node_id}/export",
            params={"run_id": sample_id},
        )
        self.assertEqual(explicit.status_code, 409, explicit.text)
        self.assertEqual(
            explicit.json()["error"]["code"], "SAMPLE_RUN_NOT_EXPORTABLE"
        )

    def test_workbench_task_export_partial_active_run(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.write_cleanup_files(task_id)

        blocked = self.client.get(f"/api/workbench/tasks/{node_id}/export")
        self.assertEqual(blocked.status_code, 409, blocked.text)
        default_partial = self.client.get(
            f"/api/workbench/tasks/{node_id}/export",
            params={"partial": "true"},
        )
        self.assertEqual(default_partial.status_code, 409, default_partial.text)
        self.assertEqual(
            default_partial.json()["error"]["code"], "TASK_EXPORT_NOT_READY"
        )
        explicit_blocked = self.client.get(
            f"/api/workbench/tasks/{node_id}/export",
            params={"run_id": task_id},
        )
        self.assertEqual(explicit_blocked.status_code, 409, explicit_blocked.text)
        self.assertEqual(
            explicit_blocked.json()["error"]["code"], "EXPORT_NOT_READY"
        )
        exported = self.client.get(
            f"/api/workbench/tasks/{node_id}/export",
            params={"partial": "true", "run_id": task_id},
        )
        self.assertEqual(exported.status_code, 200, exported.text)
        payload = self.export_manifest(exported)
        self.assertEqual(payload["selection"], "explicit_run")
        self.assertEqual(payload["requested_run_id"], task_id)

    def test_task_default_export_rejects_stale_rule_with_explicit_guidance(
        self,
    ) -> None:
        _, node_id = self.create_task_node()
        run_id = self.start_finished_run(node_id)
        self.attach_fixture_rule(node_id, version="2026.12.05-1", activate=True)

        blocked = self.client.get(f"/api/workbench/tasks/{node_id}/export")
        self.assertEqual(blocked.status_code, 409, blocked.text)
        error = blocked.json()["error"]
        self.assertEqual(error["code"], "TASK_EXPORT_NOT_READY")
        self.assertEqual(error["details"]["validity"], "STALE_RULE")
        self.assertIsNone(error["details"]["export_run_id"])
        self.assertEqual(error["details"]["stale_export_run_id"], run_id)

        detail = self.client.get(f"/api/workbench/tasks/{node_id}").json()
        self.assertEqual(detail["data"]["validity"], "STALE_RULE")
        self.assertIsNone(detail["actions"]["export_run_id"])
        tree = self.client.get("/api/workbench/tree").json()
        node = next(item for item in tree["nodes"] if item["node_id"] == node_id)
        self.assertFalse(node["data_exportable"])

        exported = self.client.get(
            f"/api/workbench/tasks/{node_id}/export",
            params={"run_id": run_id},
        )
        self.assertEqual(exported.status_code, 200, exported.text)
        manifest = self.export_manifest(exported)
        self.assertEqual(manifest["selection"], "explicit_run")
        self.assertEqual(manifest["requested_run_id"], run_id)
        self.assertEqual(manifest["task_id"], run_id)
        self.assertEqual(manifest["rule_version"], "2026.11.21-1")
        self.assertEqual(manifest["result_validity"], "STALE_RULE")
        self.assertEqual(manifest["warning_type"], "HISTORICAL_REFERENCE")
        self.assertIn("历史对照", manifest["warning"])

    def test_task_default_export_rejects_empty_and_auxiliary_runs_only(
        self,
    ) -> None:
        origin = "https://fixture.example"
        _, empty_node = self.create_task_node(input_url=f"{origin}/")
        empty = self.client.get(f"/api/workbench/tasks/{empty_node}/export")
        self.assertEqual(empty.status_code, 409, empty.text)
        self.assertEqual(
            empty.json()["error"]["details"],
            {
                "node_id": empty_node,
                "validity": "EMPTY",
                "export_run_id": None,
                "stale_export_run_id": None,
            },
        )

        _, trial_node = self.create_task_node(input_url=f"{origin}/")
        started = self.client.post(f"/api/workbench/tasks/{trial_node}/start")
        self.assertEqual(started.status_code, 202, started.text)
        trial_id = started.json()["task"]["task_id"]
        trial = self.store.get_task(trial_id)
        assert trial is not None
        self.store.update_task(
            trial_id,
            state="FINISHED",
            outcome="COMPLETED",
            input={**trial.input, "collection_mode": "sample"},
        )
        self.write_cleanup_files(trial_id)
        blocked_trial = self.client.get(f"/api/workbench/tasks/{trial_node}/export")
        self.assertEqual(blocked_trial.status_code, 409, blocked_trial.text)
        self.assertEqual(
            blocked_trial.json()["error"]["details"]["validity"], "EMPTY"
        )
        exported_trial = self.client.get(
            f"/api/workbench/tasks/{trial_node}/export",
            params={"run_id": trial_id},
        )
        self.assertEqual(exported_trial.status_code, 200, exported_trial.text)
        trial_manifest = self.export_manifest(exported_trial)
        self.assertEqual(trial_manifest["selection"], "explicit_run")
        self.assertIsNone(trial_manifest["warning_type"])

        _, targeted_node = self.create_task_node(input_url=f"{origin}/")
        started = self.client.post(
            f"/api/workbench/tasks/{targeted_node}/start",
            json={"seed_urls": [f"{origin}/p1.html"]},
        )
        self.assertEqual(started.status_code, 202, started.text)
        targeted_id = started.json()["task"]["task_id"]
        self.store.update_task(targeted_id, state="FINISHED", outcome="COMPLETED")
        self.write_cleanup_files(targeted_id)
        blocked_targeted = self.client.get(
            f"/api/workbench/tasks/{targeted_node}/export"
        )
        self.assertEqual(blocked_targeted.status_code, 409, blocked_targeted.text)
        self.assertEqual(
            blocked_targeted.json()["error"]["details"]["validity"], "EMPTY"
        )
        exported_targeted = self.client.get(
            f"/api/workbench/tasks/{targeted_node}/export",
            params={"run_id": targeted_id},
        )
        self.assertEqual(exported_targeted.status_code, 200, exported_targeted.text)

        _, cancelled_node = self.create_task_node(input_url=f"{origin}/")
        started = self.client.post(f"/api/workbench/tasks/{cancelled_node}/start")
        self.assertEqual(started.status_code, 202, started.text)
        cancelled_id = started.json()["task"]["task_id"]
        self.store.update_task(
            cancelled_id, state="CANCELLED", outcome="CANCELLED"
        )
        self.write_cleanup_files(cancelled_id)
        blocked_cancelled = self.client.get(
            f"/api/workbench/tasks/{cancelled_node}/export"
        )
        self.assertEqual(blocked_cancelled.status_code, 409, blocked_cancelled.text)
        details = blocked_cancelled.json()["error"]["details"]
        self.assertEqual(details["validity"], "PARTIAL")
        self.assertIsNone(details["export_run_id"])
        partial_cancelled = self.client.get(
            f"/api/workbench/tasks/{cancelled_node}/export",
            params={"partial": "true"},
        )
        self.assertEqual(partial_cancelled.status_code, 409, partial_cancelled.text)
        explicit_cancelled = self.client.get(
            f"/api/workbench/tasks/{cancelled_node}/export",
            params={"run_id": cancelled_id},
        )
        self.assertEqual(explicit_cancelled.status_code, 200, explicit_cancelled.text)
        cancelled_manifest = self.export_manifest(explicit_cancelled)
        self.assertEqual(cancelled_manifest["result_validity"], "CANCELLED")
        self.assertEqual(
            cancelled_manifest["warning_type"], "HISTORICAL_REFERENCE"
        )

        _, failed_node = self.create_task_node(input_url=f"{origin}/")
        started = self.client.post(f"/api/workbench/tasks/{failed_node}/start")
        self.assertEqual(started.status_code, 202, started.text)
        failed_id = started.json()["task"]["task_id"]
        self.store.update_task(failed_id, state="FINISHED", outcome="FAILED")
        self.write_cleanup_files(failed_id)
        blocked_failed = self.client.get(f"/api/workbench/tasks/{failed_node}/export")
        self.assertEqual(blocked_failed.status_code, 409, blocked_failed.text)
        self.assertIsNone(blocked_failed.json()["error"]["details"]["export_run_id"])

    def test_task_default_export_skips_newer_old_rule_and_targeted_runs(
        self,
    ) -> None:
        origin = "https://fixture.example"
        _, node_id = self.create_task_node(input_url=f"{origin}/")
        current_id = self.start_finished_run(node_id)

        self.attach_fixture_rule(
            node_id,
            version="2026.11.29-2",
            status="superseded",
            activate=False,
        )
        self.start_run_with_rule(node_id, "2026.11.29-2")

        started = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"seed_urls": [f"{origin}/p1.html"]},
        )
        self.assertEqual(started.status_code, 202, started.text)
        targeted_id = started.json()["task"]["task_id"]
        self.store.update_task(targeted_id, state="FINISHED", outcome="COMPLETED")
        self.write_cleanup_files(targeted_id)

        exported = self.client.get(f"/api/workbench/tasks/{node_id}/export")
        self.assertEqual(exported.status_code, 200, exported.text)
        manifest = self.export_manifest(exported)
        self.assertEqual(manifest["task_id"], current_id)
        self.assertEqual(manifest["selection"], "current_data")
        self.assertEqual(manifest["result_validity"], "CURRENT")
        self.assertIsNone(manifest["warning"])
        self.assertIsNone(manifest["warning_type"])

    def test_task_default_export_partial_current_is_not_history(self) -> None:
        _, node_id = self.create_task_node()
        started = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="FINISHED", outcome="PARTIAL")
        self.write_cleanup_files(task_id)

        detail = self.client.get(f"/api/workbench/tasks/{node_id}").json()
        self.assertEqual(detail["data"]["validity"], "PARTIAL")
        self.assertEqual(detail["data"]["export_run_id"], task_id)
        self.assertEqual(detail["actions"]["export_run_id"], task_id)
        tree = self.client.get("/api/workbench/tree").json()
        node = next(item for item in tree["nodes"] if item["node_id"] == node_id)
        self.assertEqual(node["data_validity"], "PARTIAL")
        self.assertTrue(node["data_exportable"])

        default = self.client.get(f"/api/workbench/tasks/{node_id}/export")
        self.assertEqual(default.status_code, 200, default.text)
        default_manifest = self.export_manifest(default)
        self.assertEqual(default_manifest["task_id"], task_id)
        self.assertEqual(default_manifest["selection"], "current_partial_data")
        self.assertEqual(default_manifest["result_validity"], "PARTIAL")
        self.assertEqual(default_manifest["warning_type"], "PARTIAL_DATA")
        self.assertIn("部分", default_manifest["warning"])
        self.assertNotIn("历史对照", default_manifest["warning"])
        self.assertEqual(default_manifest["rule_version"], "2026.11.21-1")

        explicit = self.client.get(
            f"/api/workbench/tasks/{node_id}/export",
            params={"run_id": task_id},
        )
        self.assertEqual(explicit.status_code, 200, explicit.text)
        explicit_manifest = self.export_manifest(explicit)
        self.assertEqual(explicit_manifest["selection"], "explicit_run")
        self.assertEqual(explicit_manifest["result_validity"], "PARTIAL")
        self.assertEqual(explicit_manifest["warning_type"], "PARTIAL_DATA")
        self.assertNotIn("历史对照", explicit_manifest["warning"])

    def test_task_default_export_respects_dataset_reset(self) -> None:
        _, node_id = self.create_task_node()
        run_id = self.start_finished_run(node_id)
        cleared = self.client.post(
            f"/api/workbench/tasks/{node_id}/data/clear",
            json={"request_id": "task-export-clear-1"},
        )
        self.assertEqual(cleared.status_code, 200, cleared.text)

        blocked = self.client.get(f"/api/workbench/tasks/{node_id}/export")
        self.assertEqual(blocked.status_code, 409, blocked.text)
        details = blocked.json()["error"]["details"]
        self.assertEqual(details["validity"], "EMPTY")
        self.assertIsNone(details["export_run_id"])
        tree = self.client.get("/api/workbench/tree").json()
        node = next(item for item in tree["nodes"] if item["node_id"] == node_id)
        self.assertFalse(node["data_exportable"])

        explicit = self.client.get(
            f"/api/workbench/tasks/{node_id}/export",
            params={"run_id": run_id},
        )
        self.assertEqual(explicit.status_code, 200, explicit.text)
        manifest = self.export_manifest(explicit)
        self.assertEqual(manifest["task_id"], run_id)
        self.assertEqual(manifest["result_validity"], "CURRENT")
        self.assertIsNone(manifest["warning"])
        self.assertIsNone(manifest["warning_type"])

    def test_workbench_export_normalizes_legacy_quality_status(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_finished_run(node_id)
        run_dir = self.out_root / task_id
        payload = json.loads(
            (run_dir / "task-result.json").read_text(encoding="utf-8")
        )
        payload["quality_exceptions"] = [
            {
                "source_url": "https://fixture.example/p1.html",
                "description_status": "partial",
                "partial_reason": "blocks omitted",
                "missing_reasons": {},
            }
        ]
        (run_dir / "task-result.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )

        exported = self.client.get(f"/api/workbench/tasks/{node_id}/export")
        self.assertEqual(exported.status_code, 200, exported.text)
        with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
            normalized = json.loads(archive.read("task-result.json"))
        self.assertEqual(
            normalized["quality_exceptions"][0]["description_status"], "PARTIAL"
        )

    def test_start_rejects_active_run(self) -> None:
        _, node_id = self.create_task_node()
        first = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(first.status_code, 202, first.text)
        self.assertRegex(
            first.json()["task"]["task_id"],
            r"^web-fixture\.example-\d{8}-\d{6}-[0-9a-f]{6}$",
        )
        second = self.client.post(f"/api/workbench/tasks/{node_id}/start")
        self.assertEqual(second.status_code, 409)
        self.assertEqual(
            second.json()["error"]["code"], "WORKBENCH_TASK_ACTIVE"
        )

    def start_run_with_rule(self, node_id: str, rule_version: str) -> str:
        started = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={
                "rule_version": rule_version,
                "acknowledge_historical": True,
                "acknowledge_stale": True,
                "acknowledge_unlimited": True,
            },
        )
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="FINISHED", outcome="COMPLETED")
        self.write_cleanup_files(task_id)
        return task_id

    def test_rule_version_child_lineage_is_a_warning(self) -> None:
        _, node_id = self.create_task_node()
        self.attach_fixture_rule(
            node_id, version="2026.11.29-2", status="superseded", activate=False
        )
        self.attach_fixture_rule(
            node_id,
            version="2026.11.29-3",
            status="superseded",
            activate=False,
            parent_version="2026.11.29-2",
        )
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None

        preview = self.client.get(
            f"/api/rules/{definition.rule_id}/versions/2026.11.29-2/cleanup-preview"
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(body["blockers"], [])
        self.assertTrue(body["can_purge"])
        self.assertTrue(
            any("以它为父版本" in warning for warning in body["warnings"])
        )

    def test_rule_version_batch_preview_blocks_referenced_versions(self) -> None:
        _, node_id = self.create_task_node()
        self.attach_fixture_rule(
            node_id, version="2026.11.29-2", status="superseded", activate=False
        )
        self.attach_fixture_rule(
            node_id, version="2026.11.29-3", status="superseded", activate=False
        )
        run_id = self.start_run_with_rule(node_id, "2026.11.29-3")
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None

        preview = self.client.post(
            f"/api/rules/{definition.rule_id}/versions/batch-cleanup-preview",
            json={"versions": ["2026.11.29-2", "2026.11.29-3"]},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertFalse(body["can_proceed"])
        self.assertEqual(body["deletable_versions"], ["2026.11.29-2"])
        self.assertIn("2026.11.29-3", body["blockers"])

        runs = self.client.post(
            f"/api/rules/{definition.rule_id}/versions/runs-preview",
            json={"versions": ["2026.11.29-3"]},
        )
        self.assertEqual(runs.status_code, 200, runs.text)
        run_body = runs.json()
        self.assertEqual(run_body["run_ids"], [run_id])
        self.assertTrue(run_body["can_proceed"])
        self.assertEqual(run_body["items"][0]["task_id"], run_id)

    def test_rule_version_batch_cleanup_is_all_or_nothing(self) -> None:
        _, node_id = self.create_task_node()
        self.attach_fixture_rule(
            node_id, version="2026.11.29-2", status="superseded", activate=False
        )
        self.attach_fixture_rule(
            node_id, version="2026.11.29-3", status="superseded", activate=False
        )
        self.start_run_with_rule(node_id, "2026.11.29-3")
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None

        blocked = self.client.post(
            f"/api/rules/{definition.rule_id}/versions/batch-cleanup",
            json={
                "request_id": "batch-blocked",
                "versions": ["2026.11.29-2", "2026.11.29-3"],
                "disposition": "trash",
                "accept_trash": True,
            },
        )
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(
            blocked.json()["error"]["code"], "RULE_CLEANUP_BLOCKED"
        )
        self.assertIsNotNone(
            self.store.get_rule_version(definition.rule_id, "2026.11.29-2")
        )

        cleaned = self.client.post(
            f"/api/rules/{definition.rule_id}/versions/batch-cleanup",
            json={
                "request_id": "batch-ok",
                "versions": ["2026.11.29-2"],
                "disposition": "trash",
                "accept_trash": True,
            },
        )
        self.assertEqual(cleaned.status_code, 200, cleaned.text)
        cleaned_body = cleaned.json()
        self.assertEqual(cleaned_body["status"], "DONE")
        self.assertEqual(cleaned_body["versions"], ["2026.11.29-2"])
        self.assertTrue(cleaned_body["moved_to_trash"])
        self.assertEqual(len(cleaned_body["trash_ids"]), 1)
        self.assertIsNone(
            self.store.get_rule_version(definition.rule_id, "2026.11.29-2")
        )

        replay = self.client.post(
            f"/api/rules/{definition.rule_id}/versions/batch-cleanup",
            json={
                "request_id": "batch-ok",
                "versions": ["2026.11.29-2"],
                "disposition": "trash",
                "accept_trash": True,
            },
        )
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(replay.json()["cleanup_id"], cleaned_body["cleanup_id"])

    def test_rule_version_cleanup_can_purge_associated_runs(self) -> None:
        _, node_id = self.create_task_node()
        self.attach_fixture_rule(
            node_id, version="2026.11.29-3", status="superseded", activate=False
        )
        run_id = self.start_run_with_rule(node_id, "2026.11.29-3")
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        run_dir = self.out_root / run_id
        self.assertTrue(run_dir.is_dir())

        missing_ack = self.client.post(
            f"/api/rules/{definition.rule_id}/versions/2026.11.29-3/cleanup",
            json={
                "request_id": "single-runs-confirm",
                "disposition": "purge",
                "purge_associated_runs": True,
            },
        )
        self.assertEqual(missing_ack.status_code, 409, missing_ack.text)
        self.assertEqual(
            missing_ack.json()["error"]["code"],
            "RULE_RUN_CLEANUP_CONFIRMATION_REQUIRED",
        )

        cleaned = self.client.post(
            f"/api/rules/{definition.rule_id}/versions/2026.11.29-3/cleanup",
            json={
                "request_id": "single-runs",
                "disposition": "purge",
                "purge_associated_runs": True,
                "accept_run_purge": True,
            },
        )
        self.assertEqual(cleaned.status_code, 200, cleaned.text)
        body = cleaned.json()
        self.assertEqual(body["run_cleanup"]["run_ids"], [run_id])
        self.assertEqual(body["run_cleanup"]["status"], "DONE")
        self.assertIsNone(self.store.get_task(run_id))
        self.assertIsNone(
            self.store.get_rule_version(definition.rule_id, "2026.11.29-3")
        )
        self.assertFalse(run_dir.exists())

    def test_rule_version_cleanup_blocks_active_associated_runs(self) -> None:
        _, node_id = self.create_task_node()
        self.attach_fixture_rule(
            node_id, version="2026.11.29-3", status="superseded", activate=False
        )
        started = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={
                "rule_version": "2026.11.29-3",
                "acknowledge_historical": True,
                "acknowledge_stale": True,
                "acknowledge_unlimited": True,
            },
        )
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        self.store.update_task(task_id, state="PAUSED")
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None

        preview = self.client.post(
            f"/api/rules/{definition.rule_id}/versions/runs-preview",
            json={"versions": ["2026.11.29-3"]},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertFalse(preview.json()["can_proceed"])

        blocked = self.client.post(
            f"/api/rules/{definition.rule_id}/versions/2026.11.29-3/cleanup",
            json={
                "request_id": "single-runs-active",
                "disposition": "purge",
                "purge_associated_runs": True,
                "accept_run_purge": True,
            },
        )
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertIsNotNone(
            self.store.get_rule_version(definition.rule_id, "2026.11.29-3")
        )
        self.assertIsNotNone(self.store.get_task(task_id))
