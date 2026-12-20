from __future__ import annotations

import hashlib
import json
import tempfile
import time
import unittest
from functools import cached_property
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from ecom_crawler.proxy.models import ProxyError
from ecom_crawler.runtime.models import RuleVersion, Task, WorkItem, utc_now
from ecom_crawler.runtime.runner import TaskRunner
from ecom_crawler.web.app import create_app
from ecom_crawler.web.task_views import _workbench_stop_detail
from tests.ledger_fixture import keep_test_wal_open, prepare_empty_ledger
from tests.test_execution import RULE_TEMPLATE

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


class StubProxyMonitor:
    def __init__(self, healthy: bool = True) -> None:
        self.healthy = healthy
        self.started: list[str] = []

    def proxy_health(self, url: str, **kwargs: object) -> dict[str, object]:
        ok = self.healthy
        return {
            "ok": ok,
            "url": str(url),
            "host": "127.0.0.1",
            "port": 17211,
            "error": "" if ok else "连接被拒绝",
            "latency_ms": 1 if ok else None,
            "instance": (
                None
                if ok
                else {
                    "id": "mh-offline",
                    "label": "mihomo/spider_lb_ch",
                    "status": "offline",
                    "startable": True,
                    "start_blocked_reason": "",
                }
            ),
        }

    def unhealthy_message(self, health: dict[str, object]) -> str:
        return (
            f"代理入口不可达：{health.get('url')}（{health.get('error')}）。"
            " 对应 mihomo 实例「mihomo/spider_lb_ch」未运行；"
            "请在「代理监控」页启动后重试。"
        )

    def require_proxy_health(
        self, url: str, **kwargs: object
    ) -> dict[str, object]:
        health = self.proxy_health(url)
        if health["ok"]:
            return health
        raise ProxyError(
            "PROXY_UNHEALTHY",
            self.unhealthy_message(health),
            409,
            details={"proxy": health},
        )

    def start_instance(self, instance_id: str) -> dict[str, object]:
        self.started.append(instance_id)
        return {
            "started": True,
            "instance": {"id": instance_id, "status": "online"},
            "pid": 4321,
            "log_path": "log",
        }


class RunConfigApiTests(unittest.TestCase):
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
        prepare_empty_ledger(self.db_path)
        self.app = create_app(self.db_path, self.out_root, self.rules_dir)
        self.proxy_stub = StubProxyMonitor(healthy=True)
        self.app.state.proxy_monitor = self.proxy_stub
        self.store = self.app.state.store

    @cached_property
    def client(self) -> TestClient:
        keep_test_wal_open(self, self.store)
        client = TestClient(self.app, headers=CLIENT_HEADERS)
        self.addCleanup(client.close)
        return client

    def create_task_node(
        self,
        limits: dict[str, object] | None = None,
        *,
        collection_mode: str = "formal",
        proxy: str | None = None,
    ) -> tuple[str, str]:
        group = self.client.post(
            "/api/workbench/groups", json={"name": "独立任务"}
        )
        self.assertEqual(group.status_code, 201, group.text)
        group_id = group.json()["node"]["node_id"]
        created = self.client.post(
            "/api/workbench/tasks",
            json={
                "name": "fixture.example",
                "input_url": "https://fixture.example/",
                "parent_id": group_id,
                "task_type": "product",
                "collection_mode": collection_mode,
                "limits": limits
                or {
                    "max_urls": 10,
                    "max_products": 3,
                    "max_seconds": 60,
                    "max_attempts": 1,
                },
                **({"proxy": proxy} if proxy is not None else {}),
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        node_id = created.json()["node"]["node_id"]
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        target_dir = self.rules_dir / "tasks" / node_id
        target_dir.mkdir(parents=True, exist_ok=True)
        content = (self.rules_dir / "fixture.yaml").read_text(
            encoding="utf-8"
        ).replace('rule_id: "fixture-local"', f'rule_id: "{definition.rule_id}"')
        target = target_dir / "2026.11.21-1.yaml"
        target.write_text(content, encoding="utf-8")
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        self.store.create_rule_version(
            RuleVersion(
                rule_id=definition.rule_id,
                rule_version="2026.11.21-1",
                sha256=digest,
                path=target.relative_to(self.rules_dir).as_posix(),
                status="active",
                activated_at=utc_now(),
                activated_by="test",
            )
        )
        self.store.update_workbench_task(
            node_id,
            utc_now(),
            rule_version="2026.11.21-1",
            rule_path=target.relative_to(self.rules_dir).as_posix(),
        )
        return group_id, node_id

    def start_task(self, node_id: str) -> str:
        started = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={
                "acknowledge_stale": True,
                "acknowledge_unlimited": True,
            },
        )
        self.assertEqual(started.status_code, 202, started.text)
        return started.json()["task"]["task_id"]

    def mark_budget_exhausted(
        self,
        task_id: str,
        *,
        stop_detail: str,
        pending_products: int,
        done_products: int = 2,
        navigation_state: str = "DONE",
    ) -> None:
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        self.store.update_task(
            task_id,
            state="FINISHED",
            outcome="PARTIAL",
            stop_reason="BUDGET_EXHAUSTED",
            finished_at="2026-11-27T10:00:00Z",
            counters={
                "valid_products": done_products,
                "pending_products": pending_products,
                "processed_products": done_products,
            },
        )
        self.store.add_item(
            WorkItem(
                task_id=task_id,
                item_id="nav-1",
                item_type="navigation",
                url="https://fixture.example/",
                normalized_url="https://fixture.example/",
                state=navigation_state,
            )
        )
        for index in range(done_products):
            self.store.add_item(
                WorkItem(
                    task_id=task_id,
                    item_id=f"done-{index}",
                    item_type="product",
                    url=f"https://fixture.example/done{index}.html",
                    normalized_url=f"https://fixture.example/done{index}.html",
                    state="DONE",
                )
            )
        for index in range(pending_products):
            self.store.add_item(
                WorkItem(
                    task_id=task_id,
                    item_id=f"product-{index}",
                    item_type="product",
                    url=f"https://fixture.example/p{index}.html",
                    normalized_url=f"https://fixture.example/p{index}.html",
                    state="PENDING",
                )
            )
        run_dir = self.out_root / task_id
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "task-result.json").write_text(
            json.dumps(
                {
                    "state": "FINISHED",
                    "outcome": "PARTIAL",
                    "stop_reason": "BUDGET_EXHAUSTED",
                    "stop_detail": stop_detail,
                    "counts": {
                        "valid_products": done_products,
                        "pending_products": pending_products,
                        "processed_products": done_products,
                    },
                }
            ),
            encoding="utf-8",
        )

    def test_rate_defaults_exclude_definition_overrides(self) -> None:
        self.store.set_setting(
            "collection_policy",
            json.dumps(
                {
                    "default_per_domain_rps": 2.5,
                    "default_concurrency": 3,
                }
            ),
        )
        self.store.set_setting(
            "site_rate_policies",
            json.dumps(
                {
                    "fixture.example": {
                        "per_domain_rps": 4,
                        "concurrency": 2,
                        "delay_ms": 250,
                    }
                }
            ),
        )
        _, node_id = self.create_task_node(
            limits={
                "max_urls": 10,
                "max_products": 3,
                "max_seconds": 60,
                "max_attempts": 1,
                "concurrency": 6,
                "per_domain_rps": 6,
                "delay_ms": 600,
            }
        )
        task_id = self.start_task(node_id)

        body = self.client.get(f"/api/workbench/runs/{task_id}/config").json()
        self.assertEqual(
            body["rate_defaults"],
            {"concurrency": 2, "per_domain_rps": 4.0, "delay_ms": 250},
        )
        self.assertEqual(body["limits"]["concurrency"], 6)
        self.assertEqual(body["limits"]["per_domain_rps"], 6)
        self.assertEqual(body["limits"]["delay_ms"], 600)

    def test_config_and_continue_resets_discovery_and_keeps_results(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_task(node_id)
        self.mark_budget_exhausted(
            task_id,
            stop_detail="sitemap index reached max_sitemaps",
            pending_products=2,
        )
        self.store.dismiss_workbench_runs([task_id])

        config = self.client.get(f"/api/workbench/runs/{task_id}/config")
        self.assertEqual(config.status_code, 200, config.text)
        body = config.json()
        self.assertEqual(body["stop_detail"], "sitemap index reached max_sitemaps")
        self.assertEqual(body["collection_mode"], "formal")
        self.assertIsNone(body["limits"]["max_sitemaps"])
        self.assertEqual(
            body["rate_defaults"],
            {"concurrency": 1, "per_domain_rps": 1.0, "delay_ms": 0},
        )
        self.assertTrue(body["can_continue"])
        self.assertTrue(body["reset_discovery"])
        self.assertEqual(body["pending_products"], 2)
        self.assertIn("续采会保留已采 2 条结果", body["continue_hint"])

        updated = self.client.patch(
            f"/api/workbench/runs/{task_id}/config",
            json={
                "limits": {
                    "max_seconds": 14400,
                    "max_products": 9000,
                    "max_sitemaps": 100,
                },
                "sync_definition": True,
                "action": "continue",
                "reset_discovery": True,
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        applied = updated.json()["applied"]
        self.assertTrue(applied["continued"])
        self.assertTrue(applied["run"])
        self.assertTrue(applied["definition"])
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        assert task is not None
        self.assertEqual(task.state, "QUEUED")
        self.assertIsNone(task.outcome)
        self.assertIsNone(task.stop_reason)
        self.assertIsNone(task.finished_at)
        self.assertEqual(task.limits["max_seconds"], 14400)
        self.assertEqual(task.limits["max_products"], 9000)
        self.assertEqual(task.limits["max_sitemaps"], 100)
        self.assertEqual(task.counters["run_seconds"], 0)
        self.assertNotIn("discovery_limit", task.counters)
        navigation = self.store.items(task_id, "navigation")
        self.assertEqual([item.state for item in navigation], ["PENDING"])
        products = self.store.items(task_id, "product")
        self.assertEqual(
            sorted(item.state for item in products),
            ["DONE", "DONE", "PENDING", "PENDING"],
        )
        definition = self.store.get_workbench_task_def(node_id)
        self.assertIsNotNone(definition)
        assert definition is not None
        self.assertEqual(definition.limits["max_seconds"], 14400)
        self.assertEqual(definition.limits["max_sitemaps"], 100)
        self.assertNotIn(task_id, self.store.list_workbench_dismissals())
        recent = self.client.get("/api/workbench/recent").json()["items"]
        self.assertEqual([item["task_id"] for item in recent], [task_id])

    def test_save_updates_queued_limits_and_definition_rate(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_task(node_id)

        updated = self.client.patch(
            f"/api/workbench/runs/{task_id}/config",
            json={
                "limits": {"max_seconds": 7200, "max_products": 5000},
                "rate": {
                    "concurrency": 4,
                    "per_domain_rps": 3.5,
                    "delay_ms": 250,
                },
                "sync_definition": True,
                "action": "save",
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        assert task is not None
        self.assertEqual(task.state, "QUEUED")
        self.assertEqual(task.limits["max_seconds"], 7200)
        self.assertEqual(task.limits["max_products"], 5000)
        self.assertEqual(
            task.limits["concurrency"], {"navigation": 4, "product": 4}
        )
        self.assertEqual(task.limits["fetch_delay_ms"], 250)
        self.assertEqual(task.input["rate_policy"]["per_domain_rps"], 3.5)
        self.assertEqual(task.input["rate_policy"]["delay_ms"], 250)
        definition = self.store.get_workbench_task_def(node_id)
        self.assertIsNotNone(definition)
        assert definition is not None
        self.assertEqual(definition.limits["concurrency"], 4)
        self.assertEqual(definition.limits["per_domain_rps"], 3.5)
        self.assertEqual(definition.limits["delay_ms"], 250)
        config = self.client.get(f"/api/workbench/runs/{task_id}/config").json()
        self.assertEqual(config["limits"]["max_seconds"], 7200)
        self.assertEqual(config["limits"]["concurrency"], 4)
        self.assertEqual(config["limits"]["per_domain_rps"], 3.5)
        self.assertEqual(config["limits"]["delay_ms"], 250)

    def test_save_updates_run_proxy_and_requires_resume(self) -> None:
        _, node_id = self.create_task_node(proxy="http://127.0.0.1:17397")
        task_id = self.start_task(node_id)
        claimed = self.store.claim_tasks("test-worker", 1, 60)
        self.assertEqual(claimed[0][0].state, "RUNNING")

        updated = self.client.patch(
            f"/api/workbench/runs/{task_id}/config",
            json={
                "proxy": "http://127.0.0.1:17406",
                "sync_definition": True,
                "action": "save",
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        applied = updated.json()["applied"]
        self.assertTrue(applied["run"])
        self.assertTrue(applied["definition"])
        self.assertTrue(applied["resume_required"])
        self.assertIn("代理会在暂停并继续后生效。", updated.json()["warnings"])
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        assert task is not None
        self.assertEqual(task.input["proxy"], "http://127.0.0.1:17406")
        definition = self.store.get_workbench_task_def(node_id)
        self.assertIsNotNone(definition)
        assert definition is not None
        self.assertEqual(definition.proxy, "http://127.0.0.1:17406")
        config = self.client.get(f"/api/workbench/runs/{task_id}/config").json()
        self.assertEqual(config["proxy"], "http://127.0.0.1:17406")

    def test_save_clears_run_proxy_to_direct(self) -> None:
        _, node_id = self.create_task_node(proxy="http://127.0.0.1:17397")
        task_id = self.start_task(node_id)

        updated = self.client.patch(
            f"/api/workbench/runs/{task_id}/config",
            json={"proxy": None, "sync_definition": True, "action": "save"},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertFalse(updated.json()["applied"]["resume_required"])
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        assert task is not None
        self.assertNotIn("proxy", task.input)
        definition = self.store.get_workbench_task_def(node_id)
        self.assertIsNotNone(definition)
        assert definition is not None
        self.assertIsNone(definition.proxy)
        config = self.client.get(f"/api/workbench/runs/{task_id}/config").json()
        self.assertIsNone(config["proxy"])

    def test_save_rejects_proxy_with_credentials(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_task(node_id)

        rejected = self.client.patch(
            f"/api/workbench/runs/{task_id}/config",
            json={
                "proxy": "http://user:secret@127.0.0.1:8080",
                "sync_definition": True,
                "action": "save",
            },
        )
        self.assertEqual(rejected.status_code, 422, rejected.text)
        self.assertIn("不能包含账号或密码", rejected.text)
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        assert task is not None
        self.assertNotIn("proxy", task.input)

    def test_finished_run_proxy_only_updates_definition(self) -> None:
        _, node_id = self.create_task_node(proxy="http://127.0.0.1:17397")
        task_id = self.start_task(node_id)
        self.mark_budget_exhausted(
            task_id,
            stop_detail="task budget exhausted",
            pending_products=0,
        )

        updated = self.client.patch(
            f"/api/workbench/runs/{task_id}/config",
            json={
                "proxy": "http://127.0.0.1:17406",
                "sync_definition": True,
                "action": "save",
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        applied = updated.json()["applied"]
        self.assertFalse(applied["run"])
        self.assertTrue(applied["definition"])
        self.assertIn("已结束运行的实际出口不变。", updated.json()["warnings"])
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        assert task is not None
        self.assertEqual(task.input["proxy"], "http://127.0.0.1:17397")
        definition = self.store.get_workbench_task_def(node_id)
        self.assertIsNotNone(definition)
        assert definition is not None
        self.assertEqual(definition.proxy, "http://127.0.0.1:17406")

    def test_save_unlimited_adds_cancellation_warning(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_task(node_id)
        response = self.client.patch(
            f"/api/workbench/runs/{task_id}/config",
            json={
                "limits": {"max_products": None, "max_seconds": None},
                "sync_definition": True,
                "action": "save",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn(
            "本次保存已取消对应预算上限。",
            response.json()["warnings"],
        )
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        assert task is not None
        self.assertIsNone(task.limits["max_products"])
        self.assertIsNone(task.limits["max_seconds"])

    def test_start_preview_and_start_block_unhealthy_proxy(self) -> None:
        _, node_id = self.create_task_node(proxy="http://127.0.0.1:17211")
        self.proxy_stub.healthy = False

        preview = self.client.get(f"/api/workbench/tasks/{node_id}/start-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        payload = preview.json()
        self.assertFalse(payload["proxy"]["ok"])
        self.assertEqual(payload["proxy"]["url"], "http://127.0.0.1:17211")
        self.assertEqual(payload["proxy"]["instance"]["label"], "mihomo/spider_lb_ch")
        self.assertFalse(payload["can_start"])
        self.assertIn(
            "PROXY_UNHEALTHY", [item["code"] for item in payload["blockers"]]
        )
        self.assertEqual(payload["blockers"][0]["code"], "PROXY_UNHEALTHY")

        started = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={
                "acknowledge_stale": True,
                "acknowledge_unlimited": True,
            },
        )
        self.assertEqual(started.status_code, 409, started.text)
        error = started.json()["error"]
        self.assertEqual(error["code"], "PROXY_UNHEALTHY")
        self.assertFalse(error["details"]["proxy"]["ok"])
        self.assertTrue(error["details"]["proxy"]["instance"]["startable"])
        self.assertEqual(
            self.store.list_workbench_task_runs(), []
        )
        definition = self.store.get_workbench_task_def(node_id)
        self.assertIsNotNone(definition)
        assert definition is not None
        self.assertEqual(definition.proxy, "http://127.0.0.1:17211")

        self.proxy_stub.healthy = True
        preview_ok = self.client.get(
            f"/api/workbench/tasks/{node_id}/start-preview"
        ).json()
        self.assertTrue(preview_ok["proxy"]["ok"])
        self.assertTrue(preview_ok["can_start"])
        started_ok = self.client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={
                "acknowledge_stale": True,
                "acknowledge_unlimited": True,
            },
        )
        self.assertEqual(started_ok.status_code, 202, started_ok.text)

    def test_proxy_instance_start_route_wraps_errors(self) -> None:
        response = self.client.post("/api/proxies/instances/mh-offline/start")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["started"])
        self.assertEqual(self.proxy_stub.started, ["mh-offline"])

        def fail(instance_id: str) -> dict[str, object]:
            raise ProxyError(
                "PROXY_CONFIG_MISSING",
                "缺少配置",
                409,
                details={"instance_id": instance_id},
            )

        self.proxy_stub.start_instance = fail  # type: ignore[method-assign]
        failed = self.client.post("/api/proxies/instances/mh-x/start")
        self.assertEqual(failed.status_code, 409, failed.text)
        self.assertEqual(failed.json()["error"]["code"], "PROXY_CONFIG_MISSING")
        self.assertEqual(
            failed.json()["error"]["details"], {"instance_id": "mh-x"}
        )

    def test_read_only_instance_blocks_proxy_start(self) -> None:
        read_only_app = create_app(
            self.db_path, self.out_root, self.rules_dir, read_only=True
        )
        with TestClient(read_only_app, headers=CLIENT_HEADERS) as client:
            response = client.post("/api/proxies/instances/mh-x/start")
        self.assertEqual(response.status_code, 403, response.text)
        self.assertEqual(response.json()["error"]["code"], "READ_ONLY")

    def test_resume_and_bulk_resume_check_proxy_health(self) -> None:
        _, node_id = self.create_task_node(proxy="http://127.0.0.1:17211")
        task_id = self.start_task(node_id)
        self.store.request_pause(task_id)
        self.assertEqual(self.store.get_task(task_id).state, "PAUSED")  # type: ignore[union-attr]

        self.proxy_stub.healthy = False
        blocked = self.client.post(f"/api/tasks/{task_id}/resume")
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(blocked.json()["error"]["code"], "PROXY_UNHEALTHY")
        self.assertTrue(
            blocked.json()["error"]["details"]["proxy"]["instance"]["startable"]
        )
        self.assertEqual(self.store.get_task(task_id).state, "PAUSED")  # type: ignore[union-attr]

        bulk = self.client.post(
            "/api/tasks/bulk/control",
            json={"action": "resume", "task_ids": [task_id]},
        )
        self.assertEqual(bulk.status_code, 202, bulk.text)
        result = bulk.json()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["items"][0]["code"], "PROXY_UNHEALTHY")
        self.assertFalse(result["items"][0]["ok"])
        self.assertEqual(self.store.get_task(task_id).state, "PAUSED")  # type: ignore[union-attr]

        self.proxy_stub.healthy = True
        resumed = self.client.post(f"/api/tasks/{task_id}/resume")
        self.assertEqual(resumed.status_code, 202, resumed.text)
        self.assertEqual(self.store.get_task(task_id).state, "QUEUED")  # type: ignore[union-attr]

    def test_continue_blocks_unhealthy_run_proxy(self) -> None:
        _, node_id = self.create_task_node(proxy="http://127.0.0.1:17211")
        task_id = self.start_task(node_id)
        self.mark_budget_exhausted(
            task_id, stop_detail="task budget exhausted", pending_products=1
        )
        self.proxy_stub.healthy = False
        endpoint = f"/api/workbench/runs/{task_id}/config"
        blocked = self.client.patch(endpoint, json={"action": "continue"})
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(blocked.json()["error"]["code"], "PROXY_UNHEALTHY")
        self.assertEqual(
            self.store.get_task(task_id).state, "FINISHED"  # type: ignore[union-attr]
        )
        self.proxy_stub.healthy = True
        continued = self.client.patch(endpoint, json={"action": "continue"})
        self.assertEqual(continued.status_code, 200, continued.text)
        self.assertEqual(
            self.store.get_task(task_id).state, "QUEUED"  # type: ignore[union-attr]
        )

    def test_start_uses_formal_policy_and_site_rate(self) -> None:
        self.store.set_setting(
            "collection_policy",
            json.dumps(
                {
                    "formal_unlimited": True,
                    "formal_max_products": 10000,
                    "formal_max_seconds": 3600,
                }
            ),
        )
        self.store.set_setting(
            "site_rate_policies",
            json.dumps(
                {
                    "fixture.example": {
                        "concurrency": 4,
                        "per_domain_rps": 4.0,
                        "delay_ms": 50,
                        "max_attempts": 2,
                        "backoff_ms": 1000,
                    }
                }
            ),
        )
        _, node_id = self.create_task_node(
            limits={
                "max_urls": None,
                "max_products": None,
                "max_seconds": None,
                "max_attempts": 2,
            }
        )
        task_id = self.start_task(node_id)
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        assert task is not None
        self.assertIsNone(task.limits["max_products"])
        self.assertIsNone(task.limits["max_seconds"])
        self.assertEqual(
            task.limits["concurrency"], {"navigation": 4, "product": 4}
        )
        self.assertEqual(task.limits["fetch_delay_ms"], 50)
        self.assertEqual(task.input["rate_policy"]["per_domain_rps"], 4.0)
        self.assertEqual(task.input["rate_policy"]["concurrency"], 4)
        config = self.client.get(f"/api/workbench/runs/{task_id}/config").json()
        self.assertIsNone(config["limits"]["max_navigation"])
        self.assertIsNone(config["limits"]["max_sitemaps"])

    def test_continue_rejects_cancelled_and_exhausted_empty_runs(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_task(node_id)
        self.store.update_task(
            task_id,
            state="CANCELLED",
            outcome="CANCELLED",
            stop_reason="USER_CANCELLED",
        )
        rejected = self.client.patch(
            f"/api/workbench/runs/{task_id}/config",
            json={"action": "continue"},
        )
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertEqual(
            rejected.json()["error"]["code"], "TASK_NOT_CONTINUABLE"
        )

        self.store.update_task(
            task_id,
            state="FINISHED",
            outcome="COMPLETED",
            stop_reason="NATURAL_END",
            finished_at="2026-11-27T10:00:00Z",
            counters={"valid_products": 2, "pending_products": 0},
        )
        empty = self.client.patch(
            f"/api/workbench/runs/{task_id}/config",
            json={"action": "continue"},
        )
        self.assertEqual(empty.status_code, 409, empty.text)
        self.assertEqual(empty.json()["error"]["code"], "TASK_NOT_CONTINUABLE")

    def test_continue_rejects_non_budget_error_with_pending_items(self) -> None:
        _, node_id = self.create_task_node()
        task_id = self.start_task(node_id)
        self.mark_budget_exhausted(task_id, stop_detail="max_sitemaps", pending_products=2)
        self.store.update_task(task_id, stop_reason="PLAN_ERROR", outcome="FAILED")
        endpoint = f"/api/workbench/runs/{task_id}/config"
        self.assertFalse(self.client.get(endpoint).json()["can_continue"])
        self.assertFalse(self.client.get(f"/api/tasks/{task_id}").json()["can_continue"])
        self.assertEqual(self.client.patch(endpoint, json={"action": "continue"}).status_code, 409)

    def test_cross_mode_trial_run_cannot_continue_after_switch_to_formal(
        self,
    ) -> None:
        _, node_id = self.create_task_node(collection_mode="sample")
        task_id = self.start_task(node_id)
        self.mark_budget_exhausted(
            task_id,
            stop_detail="sitemap index reached max_sitemaps",
            pending_products=2,
        )
        run_before_switch = self.store.get_task(task_id)
        assert run_before_switch is not None
        switched = self.client.patch(
            f"/api/workbench/tasks/{node_id}",
            json={"collection_mode": "formal"},
        )
        self.assertEqual(switched.status_code, 200, switched.text)
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        self.assertEqual(definition.collection_mode, "formal")
        run_after_switch = self.store.get_task(task_id)
        assert run_after_switch is not None
        self.assertEqual(run_after_switch.input, run_before_switch.input)
        self.assertEqual(run_after_switch.limits, run_before_switch.limits)
        endpoint = f"/api/workbench/runs/{task_id}/config"

        config = self.client.get(endpoint).json()
        self.assertFalse(config["can_continue"])
        self.assertTrue(config["cross_mode"])
        self.assertIn("新建正式运行", config["continue_hint"])

        detail = self.client.get(f"/api/tasks/{task_id}").json()
        self.assertFalse(detail["can_continue"])
        self.assertTrue(detail["cross_mode"])
        self.assertIn("新建正式运行", detail["continue_hint"])

        recent = self.client.get("/api/workbench/recent").json()["items"]
        item = next(entry for entry in recent if entry["task_id"] == task_id)
        self.assertFalse(item["can_continue"])
        self.assertTrue(item["cross_mode"])

        tree = self.client.get("/api/workbench/tree").json()["nodes"]
        node = next(entry for entry in tree if entry["node_id"] == node_id)
        self.assertFalse(node["current_run"]["can_continue"])
        self.assertTrue(node["current_run"]["cross_mode"])
        self.assertEqual(node["current_run"]["collection_mode"], "sample")

        before = self.store.get_task(task_id)
        assert before is not None
        rejected = self.client.patch(endpoint, json={"action": "continue"})
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertEqual(
            rejected.json()["error"]["code"], "TASK_NOT_CONTINUABLE"
        )
        self.assertIn("新建正式运行", rejected.json()["error"]["message"])
        after = self.store.get_task(task_id)
        assert after is not None
        self.assertEqual(after.state, before.state)
        self.assertEqual(after.limits, before.limits)
        self.assertEqual(after.input, before.input)


class FakeBudgetStore:
    def __init__(self, counts: dict[str, int]) -> None:
        self.counts = counts

    def item_counts(self, task_id: str, item_type: str | None = None) -> dict[str, int]:
        return dict(self.counts)


class RunnerBudgetTests(unittest.TestCase):
    def make_runner(self) -> TaskRunner:
        runner = TaskRunner.__new__(TaskRunner)
        runner.task = Task(
            task_id="budget-task",
            plan_id="fixture-local",
            plan_version="2026.11.21-1",
            task_type="product",
            limits={"max_products": 10, "max_seconds": 3600},
        )
        runner.store = FakeBudgetStore(
            {"PENDING": 1, "DONE": 10, "EXCLUDED": 0, "FAILED": 0}
        )
        runner.fetcher = SimpleNamespace(requests=0)
        runner._started_monotonic = time.monotonic() - 10
        runner._run_seconds_base = 0
        return runner

    def test_refresh_task_limits_recomputes_discovery_caps(self) -> None:
        runner = TaskRunner.__new__(TaskRunner)
        runner.task = Task(
            task_id="budget-task",
            plan_id="fixture-local",
            plan_version="2026.11.21-1",
            task_type="product",
            limits={"max_navigation": 10, "max_sitemaps": 4},
        )
        runner.rule = SimpleNamespace(
            discovery={"limits": {"max_navigation": 100, "max_sitemaps": 50}},
            sources=[{"type": "sitemap", "max_sitemaps": 50}],
        )
        runner._event = lambda *args, **kwargs: None
        runner._refresh_discovery_caps()
        self.assertEqual(runner._max_navigation, 10)
        self.assertEqual(runner._max_sitemaps, 4)
        runner._refresh_task_limits(
            SimpleNamespace(
                limits={"max_navigation": 20, "max_sitemaps": 100}
            )
        )
        self.assertEqual(runner._max_navigation, 20)
        self.assertEqual(runner._max_sitemaps, 100)

    def test_formal_collection_ignores_rule_navigation_cap(self) -> None:
        runner = TaskRunner.__new__(TaskRunner)
        runner.task = Task(
            task_id="formal-no-navigation-cap",
            plan_id="fixture-local",
            plan_version="2026.11.21-1",
            task_type="product",
            input={"collection_mode": "formal"},
            limits={},
        )
        runner.rule = SimpleNamespace(
            discovery={"limits": {"max_navigation": 2}},
            sources=[],
        )
        runner._event = lambda *args, **kwargs: None
        runner._refresh_discovery_caps()
        self.assertIsNone(runner._max_navigation)

        runner.task.input = {}
        runner._refresh_discovery_caps()
        self.assertEqual(runner._max_navigation, 2)

    def test_rule_sitemap_caps_are_not_a_default_limit(self) -> None:
        runner = TaskRunner.__new__(TaskRunner)
        runner.task = Task(
            task_id="unlimited-sitemaps",
            plan_id="fixture-local",
            plan_version="2026.11.21-1",
            task_type="product",
            limits={"max_navigation": 10},
        )
        runner.rule = SimpleNamespace(
            discovery={"limits": {"max_navigation": 100, "max_sitemaps": 4}},
            sources=[{"type": "sitemap", "max_sitemaps": 3}],
        )
        runner._event = lambda *args, **kwargs: None
        runner._refresh_discovery_caps()
        self.assertEqual(runner._max_navigation, 10)
        self.assertIsNone(runner._max_sitemaps)

    def test_time_budget_counts_across_restarts(self) -> None:
        runner = self.make_runner()
        runner.store.counts["DONE"] = 0
        runner._run_seconds_base = 3595
        self.assertTrue(runner._budget_exceeded())
        self.assertIn("任务时长达到上限", runner._budget_stop_detail())
        runner._run_seconds_base = 3000
        self.assertFalse(runner._budget_exceeded())

    def test_product_budget_is_a_hard_processing_cap(self) -> None:
        runner = self.make_runner()
        self.assertTrue(runner._budget_exceeded())
        self.assertIn(
            "商品数达到上限（10/10）", runner._budget_stop_detail()
        )
        runner.store.counts["DONE"] = 5
        self.assertFalse(runner._budget_exceeded())
        runner.store.counts["DONE"] = 10
        runner.store.counts["PENDING"] = 0
        self.assertFalse(runner._budget_exceeded())


class StopDetailTests(unittest.TestCase):
    def make_task(self, task_type: str = "product", **limits: object) -> Task:
        return Task(
            task_id="detail-task",
            plan_id="fixture-local",
            plan_version="2026.11.21-1",
            task_type=task_type,
            state="FINISHED",
            outcome="PARTIAL",
            stop_reason="BUDGET_EXHAUSTED",
            finished_at="2026-11-27T10:00:00Z",
            limits=limits,
        )

    def test_generic_budget_detail_names_the_reached_limit(self) -> None:
        task = self.make_task(max_products=10000, max_seconds=3600)
        self.assertEqual(
            _workbench_stop_detail(
                task,
                {"processed_products": 639},
                {"stop_detail": "task budget exhausted"},
            ),
            "任务时长达到入队时的上限 3600 秒（1 小时）",
        )
        self.assertEqual(
            _workbench_stop_detail(
                self.make_task(max_products=10, max_seconds=3600),
                {"processed_products": 10},
                {"stop_detail": "task budget exhausted"},
            ),
            "商品数达到入队时的上限 10",
        )
        self.assertEqual(
            _workbench_stop_detail(
                self.make_task("discovery", max_urls=5, max_seconds=3600),
                {"valid_urls": 5},
                {"stop_detail": "task budget exhausted"},
            ),
            "URL 数达到入队时的上限 5",
        )
        self.assertEqual(
            _workbench_stop_detail(
                task,
                {"processed_products": 2333},
                {"stop_detail": "sitemap index reached max_sitemaps"},
            ),
            "sitemap index reached max_sitemaps",
        )
        running = self.make_task(max_products=10000, max_seconds=3600)
        running.state = "RUNNING"
        running.outcome = None
        running.stop_reason = None
        running.finished_at = None
        self.assertIsNone(
            _workbench_stop_detail(
                running, {"processed_products": 639}, {}
            )
        )


if __name__ == "__main__":
    unittest.main()
