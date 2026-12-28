from __future__ import annotations

import hashlib
import json
import os
import queue
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest import mock

import yaml
from fastapi.testclient import TestClient

from ecom_crawler.build_models import BuildModelPool, ModelPoolError
from ecom_crawler.builds import (
    BuildError,
    BuildManager,
    _agent_egress_choice,
    _apply_change_budget,
    _apply_write_budget,
    _change_size,
    _duplicate_product_sample_error,
    _live_timeline,
    _merge_reasoning_timeline,
    _probe_robots,
    _rule_needs_browser,
    _seconds_since,
    _trace_timeline,
    _write_size,
    build_session_title,
    default_permissions,
    dependency_policy_from_env,
    normalize_permission_rules,
)
from ecom_crawler.harness.adapter import BuildSession
from ecom_crawler.harness.contracts import HarnessCapabilities, HarnessDescriptor
from ecom_crawler.harness.dependencies import DependencyPolicy
from ecom_crawler.harness.models import BuildTask, HarnessEvent, utc_now
from ecom_crawler.harness.workspace import BuildWorkspace
from ecom_crawler.runtime.models import (
    BuildRecord,
    BuildTarget,
    RuleVersion,
    WorkbenchNode,
    WorkbenchTaskDef,
)
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.web.app import create_app
from tests.ledger_fixture import keep_test_wal_open, prepare_empty_ledger
from tests.support import serve_http_fixture

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


def rule_payload(
    site_key: str = "example.fr",
    version: str = "2026.11.23-1",
    rule_id: str = "example-fr-build",
) -> dict[str, Any]:
    return {
        "schema_version": "1.1",
        "rule_id": rule_id,
        "rule_version": version,
        "kind": "declarative",
        "status": "candidate",
        "site": {
            "name": "Example",
            "entry_urls": [f"https://{site_key}/"],
            "allowed_origins": [f"https://{site_key}"],
            "allowed_path_prefixes": ["/"],
            "market": "FR",
            "locale": "fr-FR",
            "currency": "EUR",
        },
        "scope": {
            "include": [],
            "exclude": ["/cart"],
            "max_products": 2,
            "max_seconds": 30,
        },
        "capabilities": {"discovery": True, "product": True},
        "discovery": {
            "strategies": ["entry_links"],
            "entry_url": f"https://{site_key}/",
            "link_selector": "a.product",
            "product_url_patterns": ["/products/[^/]+$"],
            "url_identity": "canonical",
        },
        "fetch": {
            "default_engine": "static",
            "concurrency": 1,
            "delay_ms": 1000,
            "retry": {"max_attempts": 1, "backoff_ms": 1000},
            "timeout_ms": 45000,
            "browser": False,
        },
        "extract": {
            "fields": {
                "name": {
                    "required": True,
                    "fallbacks": [
                        {"type": "json_ld", "path": "name", "label": "json_ld"},
                        {"type": "css_text", "selector": "h1", "label": "h1"},
                    ],
                },
                "price.amount": {
                    "required": True,
                    "fallbacks": [
                        {
                            "type": "json_ld",
                            "path": "offers.price",
                            "label": "json_ld_price",
                            "take": "min_positive",
                        }
                    ],
                },
                "price.currency": {
                    "required": True,
                    "fallbacks": [
                        {
                            "type": "json_ld",
                            "path": "offers.priceCurrency",
                            "label": "json_ld_currency",
                        }
                    ],
                },
                "primary_image_url": {
                    "required": True,
                    "fallbacks": [
                        {"type": "json_ld", "path": "image", "label": "json_ld_image"}
                    ],
                },
                "source_url": {
                    "required": True,
                    "fallbacks": [{"type": "canonical", "label": "canonical"}],
                },
            }
        },
        "normalize": {
            "price": {
                "tax_basis": "exclusive_or_inclusive",
                "choose": "smaller_public_pair",
                "positive_only": True,
            },
            "description": {
                "mode": "clean_html",
                "statuses": ["complete", "partial", "not_provided", "failed"],
            },
            "options": {"exclude_quantity": True, "strip_price_delta": True},
        },
        "validate": {
            "required_fields": [
                "name",
                "price.amount",
                "price.currency",
                "primary_image_url",
                "source_url",
            ]
        },
        "output": {
            "url_list": {"enabled": True, "format": "csv"},
            "product_csv": {"enabled": True, "columns": 9, "format": "csv"},
            "task_result": True,
        },
    }


def invalid_selector_payload(site_key: str = "example.fr") -> dict[str, Any]:
    payload = rule_payload(site_key)
    payload["discovery"]["link_selector"] = "a.product:not(:first-of-type)"
    return payload


def listing_rule_payload(site_key: str = "example.fr") -> dict[str, Any]:
    payload = rule_payload(site_key)
    payload["discovery"] = {
        "sources": [
            {
                "type": "listing",
                "url": f"https://{site_key}/products",
                "product_link_selector": "a.product",
                "advance": {"type": "page_param", "param": "p", "max_pages": 2},
            }
        ],
        "product_url_patterns": ["/products/[^/]+$"],
        "url_identity": "canonical",
    }
    return payload


def headful_listing_rule_payload(site_key: str = "example.fr") -> dict[str, Any]:
    payload = listing_rule_payload(site_key)
    payload["fetch"]["default_engine"] = "stealth"
    payload["fetch"]["browser"] = {"headless": False}
    return payload


def shopify_rule_payload(site_key: str = "example.fr") -> dict[str, Any]:
    payload = rule_payload(site_key)
    payload["schema_version"] = "1.3"
    payload["scope"]["max_products"] = 10
    payload["product_source"] = {
        "type": "shopify_json",
        "url": f"https://{site_key}/products.json",
        "product_url_template": f"https://{site_key}/products/{{handle}}",
        "currency": "EUR",
        "description": {"min_chars": 200, "fallback_concurrency": 1},
        "variants": {"price": "min_positive"},
    }
    return payload


class FakeBuildAdapter:
    descriptor = HarnessDescriptor(
        id="fake",
        label="Fake Harness",
        capabilities=HarnessCapabilities(session_link=True),
    )

    def session_link(self, build_id: str) -> str | None:
        return (
            "http://127.0.0.1:49376/server/"
            "aHR0cDovLzEyNy4wLjAuMTo0OTM3Ng/session/"
            f"ses_{build_id}"
        )

    def __init__(
        self,
        root: Path,
        *,
        write_rule: bool = True,
        finish: bool = True,
        rule_payloads: list[dict[str, Any]] | None = None,
        gate: threading.Event | None = None,
        hang: bool = False,
        persisted: dict[str, BuildSession] | None = None,
        egress: dict[str, Any] | None = None,
        egress_payloads: list[dict[str, Any] | None] | None = None,
    ) -> None:
        self.root = root
        self.write_rule = write_rule
        self.finish = finish
        self.rule_payloads = rule_payloads or []
        self.gate = gate
        self.hang = hang
        self.persisted = dict(persisted or {})
        self.egress = egress
        self.egress_payloads = list(egress_payloads or [])
        self.queue: queue.Queue[HarnessEvent | None] = queue.Queue()
        self.queues: dict[str, queue.Queue[HarnessEvent | None]] = {}
        self.current_build: str | None = None
        self.sessions: dict[str, BuildSession] = {}
        self.started: list[str] = []
        self.prompts: list[tuple[str, str]] = []
        self.continued: list[tuple[str, str]] = []
        self.forked: list[tuple[str, str]] = []
        self.closed: list[str] = []
        self.canceled: list[str] = []
        self.adopted: list[str] = []
        self.detached: list[str] = []
        self.shutdown_called = False
        self.usage_payload: dict[str, Any] | None = None
        self._stop = threading.Event()

    def start_build(self, task: BuildTask) -> BuildSession:
        workspace = BuildWorkspace.create(
            self.root / "sessions", task, pause_gate=False, dependency_tool=False
        )
        session = BuildSession(
            build_id=task.build_id,
            state="CREATED",
            workspace=workspace,
            session_id=f"ses_{task.build_id}",
            harness={"name": "fake", "version": "1.0", "adapter_version": "fake/1"},
        )
        self.sessions[task.build_id] = session
        self.current_build = task.build_id
        self.started.append(task.build_id)
        self.queues[task.build_id] = queue.Queue()
        return session

    def start_build_from_fork(
        self, task: BuildTask, *, source_session_id: str
    ) -> BuildSession:
        self.forked.append((task.build_id, source_session_id))
        return self.start_build(task)

    def send_prompt(self, build_id: str, text: str) -> dict[str, Any]:
        index = len(self.prompts)
        self.prompts.append((build_id, text))
        if not self.hang:
            self._complete_async(build_id, index)
        else:
            self.sessions[build_id].state = "RUNNING"
        return {"id": "msg_fake"}

    def continue_prompt(self, build_id: str, text: str) -> dict[str, Any]:
        index = len(self.prompts)
        self.continued.append((build_id, text))
        self.prompts.append((build_id, text))
        self.sessions[build_id].state = "RUNNING"
        self.queues.setdefault(build_id, queue.Queue())
        self._complete_async(build_id, index)
        return {"id": f"msg_fake_repair_{len(self.continued)}"}

    def adopt_build(
        self,
        build_id: str,
        *,
        session_id: str,
        workspace: BuildWorkspace,
        model: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> BuildSession:
        self.adopted.append(build_id)
        session = self.sessions.get(build_id) or self.persisted.get(build_id)
        if session is None:
            session = BuildSession(
                build_id=build_id,
                state="FINISHED",
                workspace=workspace,
                session_id=session_id,
                model=model,
                outcome="interrupted",
                error=error,
            )
        self.sessions[build_id] = session
        if self.current_build is None:
            self.current_build = build_id
        self.queues.setdefault(build_id, queue.Queue())
        return session

    def detach(self, build_id: str) -> BuildSession:
        self.detached.append(build_id)
        session = self.sessions[build_id]
        if session.state not in {"CANCELLED", "FINISHED"}:
            session.state = "FINISHED"
            session.outcome = "interrupted"
            session.error = "服务停止，构建会话已中断"
        self.queues.setdefault(build_id, queue.Queue()).put(None)
        return session

    def shutdown(self) -> None:
        self.shutdown_called = True
        self._stop.set()
        for events in tuple(self.queues.values()):
            events.put(None)

    def _complete_async(self, build_id: str, index: int) -> None:
        self.sessions[build_id].state = "RUNNING"

        def complete() -> None:
            # Keep the simulated prompt asynchronous, but do not let a gated
            # completion write to the workspace after cancellation or teardown.
            session = self.sessions[build_id]
            if self.gate is not None:
                deadline = time.monotonic() + 10
                while not self.gate.wait(timeout=0.05):
                    if (
                        self._stop.is_set()
                        or session.state in {"FINISHED", "CANCELLED"}
                        or time.monotonic() >= deadline
                    ):
                        return
            if self._stop.is_set() or session.state in {"FINISHED", "CANCELLED"}:
                return
            plan = session.workspace.out_dir / "plan"
            egress = (
                self.egress_payloads[
                    min(index, len(self.egress_payloads) - 1)
                ]
                if self.egress_payloads
                else self.egress
            )
            if self.write_rule or egress is not None:
                plan.mkdir(parents=True, exist_ok=True)
            if self.write_rule:
                payload = (
                    self.rule_payloads[min(index, len(self.rule_payloads) - 1)]
                    if self.rule_payloads
                    else rule_payload()
                )
                (plan / "rule.yaml").write_text(
                    yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
                    encoding="utf-8",
                )
            if egress is not None:
                (plan / "egress.json").write_text(
                    json.dumps(egress, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
            if self.finish:
                self.emit(
                    "finished",
                    "session.execution.succeeded",
                    build_id=build_id,
                    outcome="succeeded",
                )

        threading.Thread(target=complete, name=f"fake-build-{build_id}", daemon=True).start()

    def stream_events(self, build_id: str) -> Iterator[HarnessEvent]:
        events = self.queues[build_id]
        while not self._stop.is_set():
            event = events.get()
            if event is None:
                return
            yield event

    def reply_permission(
        self,
        build_id: str,
        request_id: str,
        decision: str,
        *,
        message: str | None = None,
    ) -> None:
        return None

    def list_permissions(self, build_id: str) -> list[dict[str, Any]]:
        return []

    def request_dependency(
        self,
        build_id: str,
        request: dict[str, Any],
        *,
        approved: bool = False,
    ) -> dict[str, Any]:
        return {"status": "available", "package": request.get("package")}

    def pause(self, build_id: str) -> BuildSession:
        self.sessions[build_id].state = "PAUSING"
        return self.sessions[build_id]

    def resume(self, build_id: str) -> BuildSession:
        self.sessions[build_id].state = "RUNNING"
        return self.sessions[build_id]

    def cancel(self, build_id: str) -> BuildSession:
        self.canceled.append(build_id)
        session = self.sessions[build_id]
        session.state = "CANCELLED"
        session.outcome = "cancelled"
        return session

    def collect_artifacts(self, build_id: str) -> dict[str, str]:
        return self.sessions[build_id].workspace.artifact_map()

    def close(self, build_id: str) -> BuildSession:
        self.closed.append(build_id)
        session = self.sessions[build_id]
        was_terminal = session.state in {"CANCELLED", "FINISHED"}
        if session.state not in {"CANCELLED"}:
            session.state = "FINISHED"
            session.outcome = session.outcome or "closed"
        if not was_terminal:
            self.queues[build_id].put(None)
        return session

    def usage(self, build_id: str) -> dict[str, Any] | None:
        return self.usage_payload

    def emit(
        self, event_type: str, source_type: str, *, build_id: str | None = None, **data: Any
    ) -> None:
        target = build_id or self.current_build
        if target is None:
            self.queue.put(
                HarnessEvent(
                    type=event_type,
                    source_type=source_type,
                    session_id=None,
                    data=data,
                    created_at=utc_now(),
                )
            )
            return
        self.queues[target].put(
            HarnessEvent(
                type=event_type,
                source_type=source_type,
                session_id=None,
                data=data,
                created_at=utc_now(),
            )
        )


class SkillDiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.skills = self.root / "skills"
        self.manager = BuildManager(
            TaskStore(self.root / "tasks.db"),
            self.root / "out",
            self.root / "rules",
            adapter=FakeBuildAdapter(self.root),
            skills_dir=self.skills,
        )
        self.addCleanup(self.manager.shutdown)

    def test_skill_roots_keep_source_order_and_deduplicate(self) -> None:
        configured = self.root / "configured"
        defaults = [
            self.root / ".config" / "opencode" / "skills",
            self.root / ".claude" / "skills",
            self.root / ".agents" / "skills",
        ]
        with (
            mock.patch.object(Path, "home", return_value=self.root),
            mock.patch.dict(os.environ, {"ECOM_BUILD_SKILLS_DIR": str(configured)}),
        ):
            self.assertEqual(self.manager._skill_roots(), [self.skills, configured, *defaults])
            os.environ["ECOM_BUILD_SKILLS_DIR"] = str(self.skills)
            self.assertEqual(self.manager._skill_roots(), [self.skills, *defaults])

    def test_skill_manifest_prunes_before_descent_and_keeps_order_and_hashes(self) -> None:
        for name in (
            "z/SKILL.md", "y/nested/SKILL.md", "z/ignored.md", "guide.md",
            ".private.md", ".hidden/deep/SKILL.md", "a/node_modules/pkg/SKILL.md",
            "SKILL.md", "broken/SKILL.md",
        ):
            path = self.skills / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())
        read = Path.read_bytes

        def read_bytes(path: Path) -> bytes:
            if path.parent.name == "broken":
                raise PermissionError
            return read(path)

        missing = self.root / "missing"
        with (
            mock.patch("os.scandir", wraps=os.scandir) as scan,
            mock.patch.object(Path, "read_bytes", read_bytes),
        ):
            manifest = self.manager._skill_manifest([self.skills, missing])
        visited = {Path(call.args[0]) for call in scan.call_args_list}
        self.assertIn(self.skills / "y" / "nested", visited)
        self.assertNotIn(self.skills / ".hidden", visited)
        self.assertNotIn(self.skills / "a" / "node_modules", visited)
        self.assertEqual(manifest["roots"], [str(self.skills), str(missing)])
        entries = [
            ("skills", "SKILL.md"), ("nested", "y/nested/SKILL.md"),
            ("z", "z/SKILL.md"), ("guide", "guide.md"),
        ]
        self.assertEqual(
            manifest["items"],
            [
                {
                    "id": key,
                    "root": str(self.skills),
                    "sha256": hashlib.sha256(name.encode()).hexdigest(),
                }
                for key, name in entries
            ],
        )


class BuildWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        from ecom_crawler import build_models

        self.enterContext(mock.patch("ecom_crawler.builds._host_skill_roots", return_value=[]))
        build_models._discovery_cache = None
        build_models._metadata_cache.clear()
        self._existing_threads = set(threading.enumerate())
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        db_path = self.root / "tasks.db"
        prepare_empty_ledger(db_path)
        self.store = TaskStore(db_path)
        keep_test_wal_open(self, self.store)
        self.addCleanup(self._wait_for_build_threads)
        self.rules = self.root / "rules"
        self.rules.mkdir()
        now = utc_now()
        self.node_id = "n-example"
        self.definition = WorkbenchTaskDef(
            node_id=self.node_id,
            input_url="https://example.fr/",
            domain="example.fr",
            site_key="example.fr",
            rule_id="task-n-example",
            rule_version="",
            rule_path="",
            task_type="product",
            collection_mode="sample",
            market="FR",
            language="fr-FR",
            created_at=now,
            updated_at=now,
        )
        self.store.create_workbench_task(
            WorkbenchNode(
                node_id=self.node_id,
                node_type="task",
                name="example.fr",
                created_at=now,
                updated_at=now,
            ),
            self.definition,
        )
        self.target = BuildTarget.from_workbench_definition(self.definition)
        self.target.collection_mode = None

    def _queued_target(self) -> BuildTarget:
        """A second site target so a build can wait in the queue."""
        now = utc_now()
        definition = replace(
            self.definition,
            node_id="n-other",
            input_url="https://other.fr/",
            domain="other.fr",
            site_key="other.fr",
            rule_id="task-n-other",
            created_at=now,
            updated_at=now,
        )
        self.store.create_workbench_task(
            WorkbenchNode(
                node_id="n-other",
                node_type="task",
                name="other.fr",
                created_at=now,
                updated_at=now,
            ),
            definition,
        )
        target = BuildTarget.from_workbench_definition(definition)
        target.collection_mode = None
        return target

    def _wait_for_build_threads(self) -> None:
        # BuildManager releases its slot before dispatching the next build. A
        # watcher can already have removed itself from the manager's registry
        # but still be dispatching. Wait for the test's threads, not the slot.
        prefixes = ("build-watch-", "build-events-", "dependency-bridge-", "fake-build-")
        deadline = time.monotonic() + 5
        while True:
            pending = [
                thread
                for thread in threading.enumerate()
                if thread not in self._existing_threads and thread.name.startswith(prefixes)
            ]
            if not pending:
                break
            if time.monotonic() >= deadline:
                self.fail(f"Build fixture left threads running: {[thread.name for thread in pending]}")
            for thread in pending:
                thread.join(timeout=max(0, deadline - time.monotonic()))

    def _stop_manager(self, manager: BuildManager, adapter: FakeBuildAdapter) -> None:
        if not adapter.shutdown_called:
            manager.shutdown()

    def _manager(
        self,
        adapter: FakeBuildAdapter | None,
        *,
        adapter_factory: Callable[[], FakeBuildAdapter] | None = None,
        max_concurrent: int = 1,
        currencies: dict[str, int] | None = None,
        validator: Any | None = None,
        max_repair_rounds: int = 0,
        robots_probe: Any | None = None,
        skills_dir: Path | None = None,
        proxy_registry: Path | None = None,
        activation_mode: str = "legacy",
        extra_permissions: list[dict[str, Any]] | None = None,
        dependency_policy: DependencyPolicy | None = None,
        max_seconds: int = 10,
        browser_validation_seconds: int | None = None,
    ) -> BuildManager:
        if validator is None:

            def validator(
                rule_path: Path,
                work_dir: Path,
                max_products: int,
                max_seconds: int,
                proxy: str | None = None,
                **_: Any,
            ) -> dict[str, Any]:
                resolved = currencies or {"EUR": 2}
                currency = next(iter(resolved))
                samples = [
                    {
                        "source_url": f"https://example.fr/p/{index}",
                        "name": f"Example product {index}",
                        "price_amount": f"{index}0.00",
                        "price_currency": currency,
                        "primary_image_url": (
                            f"https://example.fr/images/{index}.jpg"
                        ),
                        "description_html": (
                            f"<p>Example product {index} description with "
                            "enough detail for the host check.</p>"
                        ),
                    }
                    for index in (1, 2)
                ]
                return {
                    "counts": {"valid_products": 2, "failed_products": 0},
                    "outcome": "COMPLETED",
                    "stop_reason": "NATURAL_END",
                    "currencies": resolved,
                    "product_samples": samples,
                }

        manager = BuildManager(
            self.store,
            self.root / "out",
            self.rules,
            adapter=adapter,
            adapter_factory=adapter_factory,
            max_concurrent=max_concurrent,
            validator=validator,
            max_seconds=max_seconds,
            validation_seconds=5,
            browser_validation_seconds=browser_validation_seconds,
            max_products=2,
            max_repair_rounds=max_repair_rounds,
            repair_seconds=5,
            activation_mode=activation_mode,
            archive_mode="off",
            robots_probe=robots_probe
            or (lambda entry_url, proxy: ("robots.txt not found", [])),
            skills_dir=skills_dir
            if skills_dir is not None
            else self.root / "skills",
            proxy_registry=proxy_registry
            if proxy_registry is not None
            else self.root / "proxy-resources.json",
            extra_permissions=extra_permissions,
            dependency_policy=dependency_policy,
        )
        if adapter is None:
            self.addCleanup(manager.shutdown)
        else:
            self.addCleanup(self._stop_manager, manager, adapter)
        return manager

    def _validator_recording_proxy(self, seen: dict[str, Any]) -> Any:
        def validator(
            rule_path: Path,
            work_dir: Path,
            max_products: int,
            max_seconds: int,
            proxy: str | None = None,
            **_: Any,
        ) -> dict[str, Any]:
            seen["proxy"] = proxy
            samples = [
                {
                    "source_url": f"https://example.fr/p/{index}",
                    "name": f"Example product {index}",
                    "price_amount": f"{index}0.00",
                    "price_currency": "EUR",
                    "primary_image_url": f"https://example.fr/images/{index}.jpg",
                    "description_html": (
                        f"<p>Example product {index} description with enough "
                        "detail for the host check.</p>"
                    ),
                }
                for index in (1, 2)
            ]
            return {
                "counts": {"valid_products": 2, "failed_products": 0},
                "outcome": "COMPLETED",
                "stop_reason": "NATURAL_END",
                "currencies": {"EUR": 2},
                "product_samples": samples,
            }

        return validator

    def _client(self, manager: BuildManager) -> TestClient:
        app = create_app(
            self.root / "tasks.db",
            self.root / "out",
            self.rules,
            build_manager=manager,
            manage_worker=False,
        )
        return TestClient(app, headers=CLIENT_HEADERS)

    def _create_task(
        self,
        client: TestClient,
        *,
        name: str = "example.fr",
        input_url: str = "https://example.fr/",
        collection_mode: str = "sample",
        market: str = "FR",
        browser_assist: bool = False,
        limits: dict[str, Any] | None = None,
    ) -> str:
        created = client.post(
            "/api/workbench/tasks",
            json={
                "name": name,
                "input_url": input_url,
                "task_type": "product",
                "collection_mode": collection_mode,
                "browser_assist": browser_assist,
                "market": market,
                "limits": limits or {},
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        return created.json()["node"]["node_id"]

    def _start_task(
        self, client: TestClient, node_id: str, payload: dict[str, Any] | None = None
    ):
        return client.post(
            f"/api/workbench/tasks/{node_id}/start", json=payload or {}
        )

    def _wait_for_build_state(
        self, client: TestClient, build_id: str, *states: str, timeout: float = 10
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        last: dict[str, Any] = {}
        while time.monotonic() < deadline:
            response = client.get(f"/api/builds/{build_id}")
            self.assertEqual(response.status_code, 200, response.text)
            last = response.json()["build"]
            if last["state"] in states:
                return last
            if last["state"] in {"FINISHED", "CANCELLED"}:
                break
            time.sleep(0.05)
        self.fail(
            f"Build {build_id} did not reach {states}: "
            f"state={last.get('state')}, outcome={last.get('outcome')}, "
            f"error={last.get('error')}"
        )

    def _wait_ready(self, client: TestClient, build_id: str, timeout: float = 10) -> dict[str, Any]:
        return self._wait_for_build_state(client, build_id, "FINISHED", "CANCELLED", timeout=timeout)

    def test_build_fixture_uses_only_its_own_skill_directory(self) -> None:
        with mock.patch.dict(os.environ, {"ECOM_BUILD_SKILLS_DIR": str(self.root / "outside")}):
            manager = self._manager(FakeBuildAdapter(self.root))
            self.assertEqual(manager._skill_roots(), [(self.root / "skills").resolve()])

    def test_seconds_since_accepts_naive_legacy_timestamps(self) -> None:
        self.assertEqual(
            _seconds_since(
                "2026-11-24 12:00:00",
                end="2026-11-24 12:00:10",
            ),
            10.0,
        )










    def test_build_permissions_share_skills_and_keep_workspace_boundaries(self) -> None:
        workspace = self.root / "out" / "build-permissions"
        skill_root = self.root / "host-skills"
        registry = self.root / "proxy-resources.json"
        rules = default_permissions(
            workspace,
            skill_roots=[str(skill_root)],
            proxy_registry=registry,
        )
        entries = {
            (str(rule["action"]), str(rule["resource"]), str(rule["effect"]))
            for rule in rules
        }
        self.assertIn(("skill", "*", "allow"), entries)
        self.assertIn(("browse_*", "*", "allow"), entries)
        self.assertIn(("htmlmini_*", "*", "allow"), entries)
        self.assertIn(("request_dependency", "*", "allow"), entries)
        self.assertIn(("websearch", "*", "allow"), entries)
        self.assertIn(("webfetch", "*", "allow"), entries)
        self.assertIn(("question", "*", "deny"), entries)
        self.assertIn(("*_*", "*", "deny"), entries)
        self.assertIn(("external_directory", "*", "deny"), entries)
        root = workspace.resolve().as_posix().rstrip("/")
        self.assertIn(("external_directory", f"{root}/input/*", "allow"), entries)
        self.assertIn(("external_directory", f"{root}/out/*", "allow"), entries)
        self.assertIn(("edit", f"{root}/input/*", "deny"), entries)
        self.assertIn(("read", f"{root}/control/*", "deny"), entries)
        self.assertIn(("read", f"{root}/logs/*", "deny"), entries)
        shared = skill_root.resolve().as_posix().rstrip("/")
        self.assertIn(("external_directory", shared, "allow"), entries)
        self.assertIn(("external_directory", f"{shared}/*", "allow"), entries)
        self.assertIn(("edit", f"{shared}/*", "deny"), entries)
        registry_path = registry.resolve().as_posix()
        self.assertIn(("external_directory", registry_path, "allow"), entries)
        self.assertIn(("read", registry_path, "allow"), entries)
        self.assertIn(("edit", registry_path, "deny"), entries)


    def test_normalize_permission_rules_rejects_unknown_effect(self) -> None:
        with self.assertRaises(BuildError):
            normalize_permission_rules(
                [{"action": "shell", "resource": "*", "effect": "maybe"}]
            )

    def test_dependency_policy_from_env_is_opt_in(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "ECOM_BUILD_PYTHON": str(Path(sys.executable)),
                "ECOM_BUILD_DEPENDENCY_ALLOWLIST": "six==1.17.0,pyyaml==6.0.3",
            },
            clear=False,
        ):
            policy = dependency_policy_from_env()
        self.assertEqual(policy.build_python, Path(sys.executable))
        self.assertEqual(policy.allowlist["six"], {"version": "1.17.0"})
        self.assertEqual(policy.allowlist["pyyaml"], {"version": "6.0.3"})
        self.assertIn("pip", policy.installers)
        self.assertIn("uv", policy.installers)

    def test_dependency_installer_configured_needs_python_and_installer(self) -> None:
        adapter = FakeBuildAdapter(self.root)
        empty = self._manager(adapter)
        self.assertFalse(empty.dependency_installer_configured)

        policy = DependencyPolicy(build_python=Path(sys.executable))
        manager = self._manager(adapter, dependency_policy=policy)
        self.assertFalse(manager.dependency_installer_configured)

        policy = DependencyPolicy(
            build_python=Path(sys.executable),
            installers={"pip": lambda *_: None},
        )
        manager = self._manager(adapter, dependency_policy=policy)
        self.assertTrue(manager.dependency_installer_configured)


    def test_build_manager_defaults_to_registered_harness(self) -> None:
        manager = BuildManager(
            self.store,
            self.root / "out-provider",
            self.rules,
        )
        self.addCleanup(manager.shutdown)
        self.assertEqual(manager.harness_id, "opencode")
        self.assertEqual(manager._harness_descriptor.label, "OpenCode")
        with (
            mock.patch.dict(os.environ, {"ECOM_BUILD_HARNESS": "missing"}),
            self.assertRaises(ValueError),
        ):
            BuildManager(self.store, self.root / "out-missing", self.rules)

    def test_build_session_title_is_human_readable(self) -> None:
        self.assertEqual(
            build_session_title(
                "repair", node_name="法国站", site_key="example.fr"
            ),
            "修复规则 · 法国站（example.fr）",
        )
        self.assertEqual(
            build_session_title("build", node_name="example.fr", site_key="example.fr"),
            "构建规则 · example.fr",
        )
        self.assertEqual(
            build_session_title("rebuild", node_name="", site_key="example.fr"),
            "重写规则 · example.fr",
        )






    def test_agent_egress_choice_parsing(self) -> None:
        registry = self.root / "proxy-resources.json"
        registry.write_text(
            json.dumps(
                {
                    "proxies": [
                        {"name": "crawler-us", "url": "http://127.0.0.1:17211"},
                        {"name": "remote-us", "url": "http://10.0.0.5:8080"},
                    ]
                }
            ),
            encoding="utf-8",
        )
        root = self.root / "egress-choice"
        plan = root / "out" / "plan"
        plan.mkdir(parents=True)
        path = plan / "egress.json"

        chosen, info = _agent_egress_choice(
            root, "http://127.0.0.1:17216", registry
        )
        self.assertEqual(chosen, "http://127.0.0.1:17216")
        self.assertEqual(info["source"], "recorded")

        path.write_text(json.dumps({"mode": "direct"}), encoding="utf-8")
        chosen, info = _agent_egress_choice(
            root, "http://127.0.0.1:17216", registry
        )
        self.assertIsNone(chosen)
        self.assertEqual(info["source"], "agent")
        self.assertEqual(info["mode"], "direct")

        path.write_text(
            json.dumps(
                {"mode": "proxy", "proxy": "http://127.0.0.1:19999"}
            ),
            encoding="utf-8",
        )
        chosen, info = _agent_egress_choice(
            root, "http://127.0.0.1:17216", registry
        )
        self.assertEqual(chosen, "http://127.0.0.1:19999")
        self.assertEqual(info["source"], "agent")

        path.write_text(
            json.dumps(
                {"mode": "proxy", "proxy": "http://10.0.0.5:8080"}
            ),
            encoding="utf-8",
        )
        chosen, info = _agent_egress_choice(root, None, registry)
        self.assertEqual(chosen, "http://10.0.0.5:8080")
        self.assertEqual(info["source"], "agent")

        path.write_text(
            json.dumps(
                {"mode": "proxy", "proxy": "http://user:pass@127.0.0.1:17211"}
            ),
            encoding="utf-8",
        )
        chosen, info = _agent_egress_choice(
            root, "http://127.0.0.1:17216", registry
        )
        self.assertEqual(chosen, "http://127.0.0.1:17216")
        self.assertEqual(info["source"], "recorded")
        self.assertIn("credentials", info["error"])

        path.write_text("{not-json", encoding="utf-8")
        chosen, info = _agent_egress_choice(
            root, "http://127.0.0.1:17216", registry
        )
        self.assertEqual(chosen, "http://127.0.0.1:17216")
        self.assertIn("invalid egress file", info["error"])






    def test_model_pool_rejects_invalid_default_model(self) -> None:
        manager = self._manager(FakeBuildAdapter(self.root))
        deepseek = "opencode-go/deepseek-v4.1-flash"
        terra = "yjwd-gpt-enterprise/gpt-6.1-terra"
        with self._client(manager) as client:
            outside = client.put(
                "/api/builds/config/models",
                json={"refs": [f"{deepseek}#high"], "default_ref": f"{terra}#medium"},
            )
            self.assertEqual(outside.status_code, 400)
            self.assertEqual(outside.json()["error"]["code"], "MODEL_POOL_INVALID")
            self.assertIsNone(manager.model_pool.default_ref)
            self.assertIsNone(self.store.get_setting("build_model_default"))

            mismatch = client.put(
                "/api/builds/config/models",
                json={"refs": [f"{deepseek}#high"], "default_ref": f"{deepseek}#max"},
            )
            self.assertEqual(mismatch.status_code, 400)
            self.assertEqual(mismatch.json()["error"]["code"], "MODEL_POOL_INVALID")

    def test_available_models_endpoint_uses_discovery(self) -> None:
        manager = self._manager(FakeBuildAdapter(self.root))
        models = [
            {
                "id": "commandcode/deepseek/deepseek-v4.1-flash",
                "provider": "commandcode",
                "model": "deepseek/deepseek-v4.1-flash",
                "label": "CommandCode DeepSeek V4.1 Flash",
                "variants": ["low", "high", "max"],
                "probe_supported": False,
                "known": True,
            },
            {
                "id": "custom/provider-model",
                "provider": "custom",
                "model": "provider-model",
                "label": "provider-model",
                "variants": [],
                "probe_supported": False,
                "known": False,
            },
        ]
        with (
            mock.patch(
                "ecom_crawler.web.builds_api.discover_models", return_value=models
            ) as discover,
            self._client(manager) as client,
        ):
            response = client.get("/api/builds/models/available?refresh=1")
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            self.assertEqual(body["models"], models)
            self.assertIsNone(body["error"])
            discover.assert_called_once()
            self.assertTrue(discover.call_args.kwargs["refresh"])

        with (
            mock.patch(
                "ecom_crawler.web.builds_api.discover_models",
                side_effect=ModelPoolError("OpenCode 模型列表读取失败"),
            ),
            self._client(manager) as client,
        ):
            response = client.get("/api/builds/models/available")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["models"], [])
            self.assertIn("读取失败", response.json()["error"])

    def test_discovery_maps_opencode_metadata(self) -> None:
        from ecom_crawler import build_models

        api_models = [
            {
                "providerID": "commandcode",
                "modelID": "deepseek/deepseek-v4.1-flash",
                "name": "CommandCode DeepSeek V4.1 Flash",
                "type": "chat",
                "enabled": True,
                "variants": [{"id": "low"}, {"id": "high"}, {"id": "max"}],
                "limit": {"context": 1_000_000, "output": 384_000},
                "capabilities": {
                    "tools": True,
                    "input": ["text", "image"],
                    "output": ["text"],
                },
                "compatibility": {"maxTokensField": "max_tokens"},
                "status": "active",
            },
            {
                "providerID": "other",
                "modelID": "plain",
                "name": "Plain Chat",
                "type": "chat",
                "enabled": True,
                "variants": [],
                "limit": {"context": 128_000, "output": 4_096},
                "capabilities": {
                    "tools": False,
                    "input": ["text"],
                    "output": ["text"],
                },
                "status": "active",
            },
            {
                "providerID": "other",
                "modelID": "embedding",
                "name": "Embedding",
                "type": "embedding",
                "enabled": True,
                "variants": [],
                "limit": {"context": 8_000, "output": 1_024},
                "capabilities": {"tools": False, "input": ["text"], "output": []},
                "status": "active",
            },
        ]
        with mock.patch.object(
            build_models,
            "_discover_from_opencode_api",
            return_value=api_models,
        ) as discover:
            models = build_models.discover_models(refresh=True)
        self.assertEqual(
            [model["id"] for model in models],
            ["commandcode/deepseek/deepseek-v4.1-flash", "other/plain"],
        )
        first = models[0]
        self.assertTrue(first["known"])
        self.assertEqual(first["label"], "CommandCode DeepSeek V4.1 Flash")
        self.assertEqual(first["variants"], ["low", "high", "max"])
        self.assertEqual(first["context_window"], 1_000_000)
        self.assertEqual(first["max_output_tokens"], 384_000)
        self.assertTrue(first["probe_supported"])
        self.assertTrue(first["capabilities"]["tools"])
        self.assertEqual(first["capabilities"]["input"], ["text", "image"])
        self.assertEqual(first["max_tokens_field"], "max_tokens")
        self.assertEqual(
            build_models.model_metadata(first["id"])["label"],
            "CommandCode DeepSeek V4.1 Flash",
        )
        discover.assert_called_once()

    def test_discovery_falls_back_to_cli_ids_when_api_is_unavailable(self) -> None:
        from ecom_crawler import build_models

        completed = mock.Mock(
            returncode=0,
            stdout=(
                "commandcode/deepseek/deepseek-v4.1-flash\n"
                "unlisted/model\n"
                "not-a-model\n"
            ),
        )
        with (
            mock.patch.object(
                build_models,
                "_discover_from_opencode_api",
                side_effect=ModelPoolError("api unavailable"),
            ),
            mock.patch.object(
                build_models, "resolve_opencode_command", return_value=["opencode"]
            ),
            mock.patch.object(
                build_models, "child_environment", return_value={}
            ),
            mock.patch.object(
                build_models.subprocess, "run", return_value=completed
            ) as run,
        ):
            models = build_models.discover_models(refresh=True)
        self.assertEqual(
            [model["id"] for model in models],
            [
                "commandcode/deepseek/deepseek-v4.1-flash",
                "unlisted/model",
            ],
        )
        self.assertTrue(models[0]["known"])
        self.assertEqual(models[0]["variants"], ["low", "high", "max"])
        self.assertFalse(models[1]["known"])
        self.assertIsNone(models[1]["context_window"])
        pool = BuildModelPool("unlisted/model#custom")
        self.assertEqual(pool.refs(), ["unlisted/model#custom"])
        run.assert_called_once()

    def test_commandcode_deepseek_is_a_known_model(self) -> None:
        from ecom_crawler.build_models import known_models

        entry = next(
            item
            for item in known_models()
            if item["id"] == "commandcode/deepseek/deepseek-v4.1-flash"
        )
        self.assertEqual(entry["label"], "CommandCode DeepSeek V4.1 Flash")
        self.assertEqual(entry["variants"], ["low", "high", "max"])
        self.assertTrue(entry["probe_supported"])


    def test_model_probe_allows_model_outside_pool(self) -> None:
        manager = self._manager(FakeBuildAdapter(self.root))
        manager.model_pool = BuildModelPool("opencode-go/deepseek-v4.1-flash#high")
        with (
            mock.patch(
                "ecom_crawler.build_models.probe_chat_detail",
                return_value={
                    "text": "OK",
                    "output_tokens": 5,
                    "reasoning_tokens": 0,
                },
            ) as probe,
            self._client(manager) as client,
        ):
            response = client.post(
                "/api/builds/models/check",
                json={"model_ref": "yjwd-gpt-enterprise/gpt-6.1-terra#medium"},
            )
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            self.assertEqual(body["status"], "ok")
            self.assertEqual(body["usage"]["output_tokens"], 5)
            self.assertEqual(body["attempts"][0]["variant"], "medium")
            self.assertEqual(probe.call_count, 1)
            self.assertNotIn(
                "yjwd-gpt-enterprise/gpt-6.1-terra",
                [model["id"] for model in client.get("/api/builds/config").json()["models"]],
            )

    def test_model_probe_retries_alternate_max_tokens_field(self) -> None:
        from ecom_crawler.harness.opencode import OpenCodeHttpError

        manager = self._manager(FakeBuildAdapter(self.root))
        manager.model_pool = BuildModelPool("")
        error = OpenCodeHttpError(400, "HTTP_ERROR", "bad parameter", None)
        with (
            mock.patch(
                "ecom_crawler.build_models.probe_chat_detail",
                side_effect=[
                    error,
                    {"text": "OK", "output_tokens": 9, "reasoning_tokens": 0},
                ],
            ) as probe,
            mock.patch(
                "ecom_crawler.build_models.model_metadata", return_value=None
            ),
            self._client(manager) as client,
        ):
            response = client.post(
                "/api/builds/models/check",
                json={"model_ref": "commandcode/deepseek/deepseek-v4.1-flash#low"},
            )
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["status"], "ok")
            self.assertEqual(probe.call_count, 2)
            self.assertEqual(
                [call.kwargs["max_tokens_field"] for call in probe.call_args_list],
                ["max_tokens", "max_completion_tokens"],
            )

    def test_probe_accepts_reasoning_or_text_activity(self) -> None:
        from ecom_crawler.harness.opencode import OpenCodeClient

        client = OpenCodeClient("http://127.0.0.1:9", "secret")
        cases = [
            (
                {"data": {"text": "", "tokens": {"input": 10, "output": 0, "reasoning": 64}}},
                64,
            ),
            (
                {"data": {"text": "OK", "tokens": {"input": 10, "output": 0, "reasoning": 0}}},
                1,
            ),
            (
                {"data": {"text": "", "tokens": {"input": 10, "output": 0, "reasoning": 0}}},
                0,
            ),
        ]
        for payload, expected in cases:
            with mock.patch.object(client, "_request", return_value=payload):
                self.assertEqual(client.generate_probe("session-1"), expected)



    def test_invalid_stored_model_pool_falls_back_to_env(self) -> None:
        self.store.set_setting("build_model_pool", "not-a-ref")
        self.store.set_setting(
            "build_model_default", "yjwd-gpt-enterprise/gpt-6.1-terra#medium"
        )
        env_pool = "opencode-go/deepseek-v4.1-flash#high"
        with mock.patch.dict(
            os.environ, {"ECOM_BUILD_MODEL_POOL": env_pool}, clear=False
        ):
            manager = self._manager(FakeBuildAdapter(self.root))
        self.assertEqual(manager.model_pool_source, "env")
        self.assertTrue(manager.model_pool_override)
        self.assertEqual(manager.model_pool.refs(), [env_pool])
        self.assertIsNone(manager.model_pool.default_ref)
        manager.reset_model_pool()
        self.assertFalse(manager.model_pool_override)
        self.assertIsNone(self.store.get_setting("build_model_pool"))
        self.assertIsNone(self.store.get_setting("build_model_default"))

    def test_model_pool_settings_write_is_read_only_guarded(self) -> None:
        app = create_app(
            self.root / "tasks.db",
            self.root / "out",
            self.rules,
            read_only=True,
        )
        with TestClient(app, headers=CLIENT_HEADERS) as client:
            response = client.put(
                "/api/builds/config/models",
                json={"refs": ["opencode-go/deepseek-v4.1-flash#high"]},
            )
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["error"]["code"], "READ_ONLY")
            self.assertIsNone(self.store.get_setting("build_model_pool"))

    def _wait_for_finished_build(self, build_id: str) -> BuildRecord:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            current = self.store.get_build(build_id)
            if current is not None and current.state == "FINISHED":
                return current
            time.sleep(0.05)
        self.fail(f"Build {build_id} did not finish: {self.store.get_build(build_id)}")

    def test_per_build_wall_clock_budget_times_out(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        record = manager.start(self.target, max_seconds=1)
        current = self._wait_for_finished_build(record.build_id)
        self.assertEqual(current.outcome, "failed", current)
        self.assertIn("wall-clock budget", current.error or "")
        self.assertIn("1s", current.error or "")
        self.assertIn(record.build_id, adapter.detached)
        self.assertNotIn(record.build_id, adapter.canceled)
        manager.shutdown()

    def test_per_build_budget_overrides_shorter_global_default(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter, max_seconds=1)
        past_default = threading.Event()
        resume = threading.Event()

        # Advance only the build watcher's clock. Pause after it has checked
        # the budget at 2s, then let the same watcher reach the 4s deadline.
        with mock.patch("ecom_crawler.builds.time", wraps=time) as clock:
            clock.monotonic.return_value = 0.0

            def advance(seconds: float) -> None:
                if clock.monotonic.return_value >= 2 and not resume.is_set():
                    past_default.set()
                    if not resume.wait(5):
                        raise TimeoutError("budget test did not release the watcher")
                clock.monotonic.return_value += seconds

            clock.sleep.side_effect = advance
            record = manager.start(self.target, max_seconds=4)
            try:
                self.assertTrue(past_default.wait(5), "watcher stopped at the global limit")
                current = self.store.get_build(record.build_id)
                assert current is not None
                self.assertEqual(current.state, "RUNNING", current)
                self.assertNotIn(record.build_id, adapter.detached)
                self.assertNotIn(record.build_id, adapter.canceled)
                resume.set()
                current = self._wait_for_finished_build(record.build_id)
                self.assertEqual(current.outcome, "failed", current)
                self.assertEqual(current.error_class, "budget", current)
                self.assertIn("4s", current.error or "")
                self.assertIn(record.build_id, adapter.detached)
                self.assertNotIn(record.build_id, adapter.canceled)
            finally:
                resume.set()
                manager.shutdown()

    def test_total_wall_clock_budget_overrides_initial_turn_budget(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        record = manager.start(
            self.target, max_seconds=60, max_total_seconds=1
        )
        current = self._wait_for_finished_build(record.build_id)
        self.assertEqual(current.outcome, "failed", current)
        self.assertEqual(current.error_class, "budget", current)
        self.assertIn("total wall-clock budget", current.error or "")
        self.assertIn(record.build_id, adapter.detached)
        self.assertNotIn(record.build_id, adapter.canceled)
        manager.shutdown()

    def test_explicit_reasoning_switches_override_dev_trace(self) -> None:
        env = {
            "ECOM_BUILD_DEV_TRACE": "1",
            "ECOM_BUILD_CAPTURE_REASONING": "0",
            "ECOM_BUILD_PERSIST_REASONING": "0",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            adapter = FakeBuildAdapter(self.root, hang=True)
            manager = self._manager(adapter)
            self.assertFalse(manager.reasoning_capture_enabled)
            self.assertFalse(manager.persist_reasoning_enabled)
            manager.shutdown()





    def test_continue_requires_live_session(self) -> None:
        self.store.create_build(
            BuildRecord(
                build_id="build-old",
                site_key="example.fr",
                state="FINISHED",
                outcome="failed",
                error="old failure",
            )
        )
        manager = self._manager(FakeBuildAdapter(self.root))
        with self._client(manager) as client:
            response = client.post(
                "/api/builds/build-old/continue",
                json={
                    "request_id": "continue-old",
                    "message": "try again",
                },
                headers=CLIENT_HEADERS,
            )
            self.assertEqual(response.status_code, 409, response.text)
            self.assertEqual(
                response.json()["error"]["code"], "BUILD_SESSION_UNAVAILABLE"
            )
            continuation = self.store.get_build_continuation("continue-old")
            assert continuation is not None
            self.assertEqual(continuation.state, "FAILED")








    def test_build_continues_when_robots_disallows(self) -> None:
        adapter = FakeBuildAdapter(self.root)
        manager = self._manager(
            adapter,
            robots_probe=lambda entry_url, proxy: (
                "robots.txt disallows the entry URL",
                ["https://example.fr/sitemap.xml"],
            ),
        )
        record = manager.start(self.target)
        self.assertIn(record.build_id, adapter.sessions)
        self.assertEqual(len(adapter.prompts), 1)
        workspace = Path(adapter.sessions[record.build_id].workspace.root)
        brief = (workspace / "input" / "build-brief.md").read_text(encoding="utf-8")
        agents = (workspace / "work" / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("https://example.fr/sitemap.xml", brief)
        self.assertIn("Do not fetch, print or read robots.txt", agents)
        self.assertIn("Do not analyze", agents)
        self.assertNotIn("If it disallows", brief)
        manager.shutdown()

    def test_build_brief_includes_the_operator_note(self) -> None:
        self.store.update_workbench_task(
            self.node_id,
            utc_now(),
            note="必须优先使用 sitemap.xml，并验证路径式类目分页。",
        )
        self.target = BuildTarget.from_workbench_definition(
            self.store.get_workbench_task_def(self.node_id)
        )
        self.target.collection_mode = None
        adapter = FakeBuildAdapter(self.root)
        manager = self._manager(adapter)
        record = manager.start(self.target)
        workspace = Path(adapter.sessions[record.build_id].workspace.root)
        brief = (workspace / "input" / "build-brief.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("必须优先使用 sitemap.xml", brief)
        manager.shutdown()

    def test_build_id_includes_the_site_slug(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        record = manager.start(self.target)
        self.assertRegex(
            record.build_id,
            r"^build-example\.fr-[0-9a-f]{12}$",
        )
        manager.cancel(record.build_id)
        manager.shutdown()

    def test_build_prompt_and_agent_rules_use_chinese(self) -> None:
        adapter = FakeBuildAdapter(self.root)
        manager = self._manager(adapter)
        record = manager.start(self.target)
        workspace = Path(adapter.sessions[record.build_id].workspace.root)

        prompt = adapter.prompts[-1][1]
        self.assertIn("构建规则包", prompt)
        self.assertIn("build-brief.md", prompt)

        agents = (workspace / "work" / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("## 语言", agents)
        self.assertIn("简体中文", agents)
        self.assertIn("build-notes.md", agents)
        manager.shutdown()

    def test_build_injects_engine_capabilities(self) -> None:
        adapter = FakeBuildAdapter(self.root)
        manager = self._manager(adapter)
        record = manager.start(self.target)
        workspace = Path(adapter.sessions[record.build_id].workspace.root)
        card = workspace / "input" / "engine-capabilities.md"
        self.assertTrue(card.is_file())
        self.assertIn("## 发现来源", card.read_text(encoding="utf-8"))
        task = json.loads(
            (workspace / "input" / "build-task.json").read_text(encoding="utf-8")
        )
        meta = task["engine_capabilities"]
        self.assertTrue(meta["injected"])
        self.assertTrue(meta["version"])
        self.assertEqual(len(meta["sha256"]), 64)
        agents = (workspace / "work" / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("engine-capabilities.md", agents)
        brief = (workspace / "input" / "build-brief.md").read_text(encoding="utf-8")
        self.assertIn("Runtime: build Python is", brief)
        runtime = json.loads(
            (workspace / "input" / "runtime.json").read_text(encoding="utf-8")
        )
        self.assertTrue(runtime["build_python"])
        self.assertIn(
            runtime["source"], {"crawl_baseline", "env", "explicit", "host"}
        )
        self.assertIn("## Python runtime", agents)
        self.assertIn(str(runtime["build_python"]), agents)
        manager.shutdown()

    def test_model_vision_support_reads_discovered_modalities(self) -> None:
        from unittest.mock import patch

        from ecom_crawler.builds import _model_vision_support

        model = {"providerID": "commandcode", "id": "deepseek/deepseek-v4.1-flash"}
        with patch(
            "ecom_crawler.builds.model_metadata",
            return_value={"capabilities": {"input": ["text", "image"]}},
        ):
            self.assertEqual(_model_vision_support(model), "supported")
        with patch(
            "ecom_crawler.builds.model_metadata",
            return_value={"capabilities": {"input": ["text"]}},
        ):
            self.assertEqual(_model_vision_support(model), "unsupported")
        with patch("ecom_crawler.builds.model_metadata", return_value=None):
            self.assertEqual(
                _model_vision_support({"providerID": "other", "id": "plain"}),
                "unknown",
            )

    def test_attribute_profile_matches_category_family(self) -> None:
        from ecom_crawler.builds import _attribute_profile

        self.assertEqual(_attribute_profile("体育用品")["key"], "sports")
        self.assertEqual(_attribute_profile("农业用品")["key"], "agriculture")
        self.assertEqual(_attribute_profile("服装鞋帽")["key"], "wearables")
        self.assertEqual(_attribute_profile("家居")["key"], "generic")

    def test_build_workspace_includes_probe_tools(self) -> None:
        adapter = FakeBuildAdapter(self.root)
        manager = self._manager(adapter)
        record = manager.start(self.target)
        workspace = Path(adapter.sessions[record.build_id].workspace.root)
        probe = workspace / "work" / "probe.py"
        self.assertTrue(probe.is_file())
        self.assertIn("ecom_crawler.build_tools", probe.read_text(encoding="utf-8"))
        agents = (workspace / "work" / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("## Workspace tools", agents)
        self.assertIn("probe.py capture", agents)
        self.assertIn("probe.py attributes", agents)
        self.assertIn("probe.py sources", agents)
        self.assertIn("## Attribute audit", agents)
        self.assertIn("## Model modality", agents)
        self.assertIn("This build model accepts image input", agents)
        brief = (workspace / "input" / "build-brief.md").read_text(encoding="utf-8")
        self.assertIn("Workspace tools", brief)
        self.assertIn("\n- Workspace tools", brief)
        self.assertIn("Model input modalities: `text, image`", brief)
        self.assertNotIn("packages.- Workspace", brief)
        manager.shutdown()

    def test_efficiency_report_api_reads_build_trace(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        record = manager.start(self.target)
        workspace = Path(adapter.sessions[record.build_id].workspace.root)
        (workspace / "out" / "trace.json").write_text(
            json.dumps(
                {
                    "build_id": record.build_id,
                    "counts": {
                        "tools": 2,
                        "failed_tools": 1,
                        "by_tool": {"shell": 2},
                        "messages": 1,
                    },
                    "tools": [
                        {"name": "shell", "status": "completed", "duration_ms": 10},
                        {"name": "shell", "status": "failed", "duration_ms": 20},
                    ],
                    "validation": {
                        "status": "FAILED",
                        "status_reasons": ["selector_not_found"],
                    },
                    "time": {
                        "created_at": "2026-12-03T10:00:00Z",
                        "updated_at": "2026-12-03T10:00:01Z",
                    },
                }
            ),
            encoding="utf-8",
        )
        with self._client(manager) as client:
            response = client.get(f"/api/builds/{record.build_id}/efficiency")
            self.assertEqual(response.status_code, 200, response.text)
            payload = response.json()
            self.assertTrue(payload["available"])
            self.assertEqual(payload["tools"]["failed"], 1)
            self.assertIn(
                "validation_failed",
                {signal["code"] for signal in payload["signals"]},
            )
        manager.shutdown()

    def test_build_visual_evidence_manifest_and_image(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        record = manager.start(self.target)
        workspace = Path(adapter.sessions[record.build_id].workspace.root)
        visual = workspace / "out" / "evidence" / "visual"
        visual.mkdir(parents=True)
        (visual / "baseline.json").write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "product_url": "https://example.fr/p/1",
                    "viewport": {"width": 800, "height": 600},
                    "capture": {
                        "screenshot": "product-viewport.png",
                        "product_image": "product-image.jpg",
                    },
                    "expected": {
                        "name": "Example Product",
                        "price_amount": 12.5,
                        "price_currency": "EUR",
                    },
                    "review": {"status": "pending_manual"},
                }
            ),
            encoding="utf-8",
        )
        (visual / "compare.md").write_text("# compare\n", encoding="utf-8")
        (visual / "product-viewport.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        (visual / "product-image.jpg").write_bytes(b"\xff\xd8\xff\xd9")
        with self._client(manager) as client:
            response = client.get(f"/api/builds/{record.build_id}/messages")
            self.assertEqual(response.status_code, 200, response.text)
            evidence = response.json()["visual_evidence"]
            self.assertTrue(evidence["available"])
            self.assertEqual(evidence["status"], "complete")
            kinds = {item["kind"]: item for item in evidence["items"]}
            self.assertEqual(set(kinds), {"screenshot", "product_image"})
            self.assertEqual(
                evidence["baseline"]["expected"]["name"], "Example Product"
            )
            image = client.get(kinds["screenshot"]["url"])
            self.assertEqual(image.status_code, 200, image.text)
            self.assertEqual(image.headers["content-type"], "image/png")
            baseline_route = client.get(
                f"/api/builds/{record.build_id}/visual/baseline.json"
            )
            self.assertEqual(baseline_route.status_code, 404)
        with self.assertRaises(KeyError):
            manager.visual_file(record.build_id, "../secret.txt")
        manager.shutdown()

    def test_messages_attach_inline_images_to_tool_actions(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        record = manager.start(self.target)
        workspace = Path(adapter.sessions[record.build_id].workspace.root)
        visual = workspace / "out" / "evidence" / "visual"
        visual.mkdir(parents=True)
        image = visual / "product-viewport.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\n")
        (workspace / "out" / "trace.json").write_text(
            json.dumps(
                {
                    "tools": [
                        {
                            "name": "read",
                            "status": "completed",
                            "input": {"path": str(image)},
                            "output": "",
                            "duration_ms": 5,
                        },
                        {
                            "name": "shell",
                            "status": "completed",
                            "input": {"command": "python capture.py"},
                            "output": "saved image: product-viewport.png",
                            "duration_ms": 10,
                        },
                    ],
                    "messages": [],
                    "reasoning": [],
                    "time": {
                        "created_at": "2026-12-04T00:00:00Z",
                        "updated_at": "2026-12-04T00:00:01Z",
                    },
                }
            ),
            encoding="utf-8",
        )

        payload = manager.messages(record.build_id)
        tools = {
            item["name"]: item
            for item in payload["timeline"]
            if item["kind"] == "tool"
        }
        self.assertEqual(
            tools["read"]["images"][0]["name"],
            "out/evidence/visual/product-viewport.png",
        )
        self.assertEqual(
            tools["shell"]["images"][0]["url"],
            tools["read"]["images"][0]["url"],
        )
        with self._client(manager) as client:
            response = client.get(tools["read"]["images"][0]["url"])
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["content-type"], "image/png")
            self.assertEqual(
                client.get(
                    f"/api/builds/{record.build_id}/file?path=../secret.png"
                ).status_code,
                404,
            )
            self.assertEqual(
                client.get(
                    f"/api/builds/{record.build_id}/file"
                    "?path=out/plan/rule.yaml"
                ).status_code,
                404,
            )
        manager.shutdown()

    def test_build_assist_adds_operator_guidance(self) -> None:
        adapter = FakeBuildAdapter(self.root)
        manager = self._manager(adapter)
        record = manager.start(self.target, build_assist=True)
        self.assertTrue(record.request.get("build_assist"))
        workspace = Path(adapter.sessions[record.build_id].workspace.root)
        brief = (workspace / "input" / "build-brief.md").read_text(encoding="utf-8")
        self.assertIn("## Operator-assisted build", brief)
        self.assertIn("--headful", brief)
        self.assertIn("also controls the production run", brief)
        manager.shutdown()

    def test_build_without_assist_forbids_headful(self) -> None:
        adapter = FakeBuildAdapter(self.root)
        manager = self._manager(adapter)
        record = manager.start(self.target)
        self.assertFalse(record.request.get("build_assist"))
        workspace = Path(adapter.sessions[record.build_id].workspace.root)
        brief = (workspace / "input" / "build-brief.md").read_text(encoding="utf-8")
        self.assertIn("## Headful browser disabled", brief)
        self.assertIn("Do not use `--headful`", brief)
        manager.shutdown()

    def test_robots_probe_extracts_sitemap_lines(self) -> None:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path == "/robots.txt":
                    body = (
                        b"User-agent: *\n"
                        b"Disallow: /\n"
                        b"Crawl-delay: 10\n"
                        b"Sitemap: https://example.test/sitemap.xml\n"
                        b"Sitemap: /sitemap-products.xml\n"
                    )
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_error(404)

            def log_message(self, format: str, *args: Any) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        with serve_http_fixture(server):
            note, sitemaps = _probe_robots(
                f"http://127.0.0.1:{server.server_port}/"
            )
        self.assertIn("2", note)
        self.assertEqual(
            sitemaps,
            [
                "https://example.test/sitemap.xml",
                f"http://127.0.0.1:{server.server_port}/sitemap-products.xml",
            ],
        )
        self.assertNotIn("Disallow", note)
        self.assertNotIn("Crawl-delay", note)















    def test_regression_skips_html_to_product_source_switch(self) -> None:
        adapter = FakeBuildAdapter(self.root)
        manager = self._manager(adapter)
        source_path = self.rules / "source-html.yaml"
        source_path.write_text(
            yaml.safe_dump(rule_payload(), sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        new_rule = mock.Mock(product_source={"type": "shopify_json"})
        with mock.patch.object(
            manager, "_source_rule_path", return_value=source_path
        ):
            result = manager._run_regression(
                mock.Mock(mode="repair"),
                None,
                [{"source_url": "https://example.fr/p/1"}],
                self.root / "regression-switch",
                None,
                {},
                has_parent=True,
                new_rule=new_rule,
            )
        self.assertFalse(result["executed"])
        self.assertFalse(result["required"])
        self.assertEqual(result["regressions"], [])
        self.assertIn("product_source", result["reason"])

    def test_reinstall_same_build_rule_version_is_idempotent(self) -> None:
        adapter = FakeBuildAdapter(self.root)
        manager = self._manager(adapter)
        rule_path = self.root / "idempotent-rule.yaml"
        rule_path.write_text(
            yaml.safe_dump(
                rule_payload(version="2026.11.24-9"),
                sort_keys=False,
                allow_unicode=True,
            ),
            encoding="utf-8",
        )
        record = mock.Mock(
            build_id="build-idempotent",
            site_key="example.fr",
            mode="build",
            proxy=None,
            feedback_id=None,
        )
        record.request = {
            "target": {
                "name": "example.fr",
                "input_url": "https://example.fr/",
                "site_key": "example.fr",
                "domain": "example.fr",
            }
        }
        counts = {"valid_products": 2, "failed_products": 0}
        task_result = {
            "stop_reason": "NATURAL_END",
            "outcome": "COMPLETED",
            "currencies": {"EUR": 2},
        }
        first = manager._install_rule(rule_path, record, counts, task_result)
        second = manager._install_rule(rule_path, record, counts, task_result)
        self.assertEqual(first[2], second[2])
        self.assertEqual(first[3], second[3])
        stored = self.store.get_rule_version("example-fr-build", "2026.11.24-9")
        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored.sha256, first[3])


    def test_stealth_rule_counts_as_browser_for_validation_budget(self) -> None:
        rule = mock.Mock(
            kind="declarative",
            fetch={"default_engine": "stealth"},
        )
        self.assertTrue(_rule_needs_browser(rule))
        rule = mock.Mock(
            kind="declarative",
            fetch={
                "default_engine": "static",
                "per_url_type": {"product": {"engine": "stealth"}},
            },
        )
        self.assertTrue(_rule_needs_browser(rule))

    def test_build_timeline_merges_trace_parts(self) -> None:
        trace = {
            "messages": [
                {"created_at": "2026-11-23T04:00:03Z", "text": "written"},
            ],
            "reasoning": [
                {"created_at": "2026-11-23T04:00:01Z", "text": "inspect"},
            ],
            "tools": [
                {
                    "created_at": "2026-11-23T04:00:02Z",
                    "name": "read",
                    "status": "completed",
                    "input": {"path": "brief.md"},
                    "output": "ok",
                    "duration_ms": 12,
                    "change": {
                        "path": "brief.md",
                        "additions": 1,
                        "deletions": 0,
                        "hunks": [],
                        "truncated": False,
                    },
                }
            ],
        }
        timeline, truncated = _trace_timeline(trace)
        self.assertFalse(truncated)
        self.assertEqual(
            [item["kind"] for item in timeline],
            ["reasoning", "tool", "text"],
        )
        self.assertEqual(timeline[1]["change"]["additions"], 1)

    def test_merge_reasoning_timeline_keeps_live_reasoning(self) -> None:
        trace_timeline = [
            {
                "kind": "tool",
                "created_at": "2026-11-23T04:00:02Z",
                "name": "read",
                "status": "success",
            },
            {
                "kind": "text",
                "created_at": "2026-11-23T04:00:03Z",
                "text": "done",
            },
        ]
        live_timeline = [
            {
                "kind": "reasoning",
                "created_at": "2026-11-23T04:00:01Z",
                "text": "inspect",
            },
            {
                "kind": "tool",
                "created_at": "2026-11-23T04:00:02Z",
                "name": "read",
                "status": "success",
            },
            {
                "kind": "reasoning",
                "created_at": "2026-11-23T04:00:04Z",
                "text": "finish",
            },
        ]
        merged = _merge_reasoning_timeline(trace_timeline, live_timeline)
        self.assertEqual(
            [item["kind"] for item in merged],
            ["reasoning", "tool", "text", "reasoning"],
        )
        self.assertEqual(merged[0]["text"], "inspect")
        self.assertEqual(merged[-1]["text"], "finish")

    def test_build_timeline_groups_live_deltas(self) -> None:
        from types import SimpleNamespace

        events = [
            SimpleNamespace(
                type="reasoning",
                data={"delta": "first "},
                created_at="2026-11-23T04:00:01Z",
            ),
            SimpleNamespace(
                type="reasoning",
                data={"delta": "second"},
                created_at="2026-11-23T04:00:02Z",
            ),
            SimpleNamespace(
                type="tool_started",
                data={"tool": "read"},
                created_at="2026-11-23T04:00:03Z",
            ),
            SimpleNamespace(
                type="tool_finished",
                data={"status": "success"},
                created_at="2026-11-23T04:00:04Z",
            ),
            SimpleNamespace(
                type="message_delta",
                data={"delta": "done"},
                created_at="2026-11-23T04:00:05Z",
            ),
        ]
        timeline, truncated = _live_timeline(events)
        self.assertFalse(truncated)
        self.assertEqual([item["kind"] for item in timeline], ["reasoning", "tool", "text"])
        self.assertEqual(timeline[0]["text"], "first second")
        self.assertEqual(timeline[1]["status"], "success")
        self.assertEqual(timeline[2]["text"], "done")

    def test_build_timeline_exposes_partial_text_before_turn_finishes(self) -> None:
        from types import SimpleNamespace

        events = [
            SimpleNamespace(
                type="message_delta",
                data={"delta": "Hel"},
                created_at="2026-12-05T04:00:01Z",
            )
        ]
        timeline, _ = _live_timeline(events)
        self.assertEqual(timeline[0]["text"], "Hel")
        events.append(
            SimpleNamespace(
                type="message_delta",
                data={"delta": "lo"},
                created_at="2026-12-05T04:00:02Z",
            )
        )
        timeline, _ = _live_timeline(events)
        self.assertEqual(len(timeline), 1)
        self.assertEqual(timeline[0]["text"], "Hello")

    def test_build_timeline_splits_text_and_reasoning_across_turns(self) -> None:
        from types import SimpleNamespace

        events = [
            SimpleNamespace(
                type="reasoning",
                data={"delta": "旧思考"},
                created_at="2026-12-05T04:00:01Z",
            ),
            SimpleNamespace(
                type="message_delta",
                data={"delta": "旧回复"},
                created_at="2026-12-05T04:00:02Z",
            ),
            SimpleNamespace(
                type="finished",
                data={"outcome": "succeeded"},
                created_at="2026-12-05T04:00:03Z",
            ),
            SimpleNamespace(
                type="prompt_sent",
                data={"characters": 3, "repair": True},
                created_at="2026-12-05T04:10:00Z",
            ),
            SimpleNamespace(
                type="reasoning",
                data={"delta": "新思考"},
                created_at="2026-12-05T04:10:01Z",
            ),
            SimpleNamespace(
                type="message_delta",
                data={"delta": "新回复"},
                created_at="2026-12-05T04:10:02Z",
            ),
        ]
        timeline, truncated = _live_timeline(events)

        self.assertFalse(truncated)
        self.assertEqual(
            [item["kind"] for item in timeline],
            ["reasoning", "text", "reasoning", "text"],
        )
        self.assertEqual(
            [item["text"] for item in timeline],
            ["旧思考", "旧回复", "新思考", "新回复"],
        )
        self.assertEqual(timeline[1]["created_at"], "2026-12-05T04:00:02Z")
        self.assertEqual(timeline[3]["created_at"], "2026-12-05T04:10:02Z")

    def test_build_timeline_keeps_final_reasoning_out_of_text_block(self) -> None:
        from types import SimpleNamespace

        events = [
            SimpleNamespace(
                type="reasoning",
                source_type="session.reasoning.delta",
                data={"delta": "think"},
                created_at="2026-12-05T04:00:01Z",
            ),
            SimpleNamespace(
                type="progress",
                source_type="session.text.started",
                data={"phase": "text_started"},
                created_at="2026-12-05T04:00:02Z",
            ),
            SimpleNamespace(
                type="message_delta",
                source_type="session.text.delta",
                data={"delta": "answer"},
                created_at="2026-12-05T04:00:03Z",
            ),
            SimpleNamespace(
                type="reasoning",
                source_type="session.reasoning.ended",
                data={"delta": "think"},
                created_at="2026-12-05T04:00:04Z",
            ),
            SimpleNamespace(
                type="message_delta",
                source_type="session.text.delta",
                data={"delta": " more"},
                created_at="2026-12-05T04:00:05Z",
            ),
            SimpleNamespace(
                type="progress",
                source_type="session.text.ended",
                data={"phase": "text_ended"},
                created_at="2026-12-05T04:00:06Z",
            ),
        ]
        timeline, truncated = _live_timeline(events)

        self.assertFalse(truncated)
        self.assertEqual([item["kind"] for item in timeline], ["reasoning", "text"])
        self.assertEqual(timeline[0]["text"], "think")
        self.assertEqual(timeline[1]["text"], "answer more")

    def test_messages_prefers_live_events_during_continuation(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        record = manager.start(self.target)
        workspace = Path(adapter.sessions[record.build_id].workspace.root)
        (workspace / "out" / "trace.json").write_text(
            json.dumps(
                {
                    "messages": [
                        {
                            "created_at": "2026-12-05T04:00:00Z",
                            "role": "assistant",
                            "text": "old trace",
                        }
                    ],
                    "reasoning": [],
                    "tools": [],
                }
            ),
            encoding="utf-8",
        )
        service = manager._service_for(record.build_id)
        service.events[record.build_id].append(
            HarnessEvent(
                type="build_created",
                source_type="build.created",
                session_id=None,
                data={},
                created_at="2026-12-05T04:00:00Z",
            )
        )
        service.events[record.build_id].append(
            HarnessEvent(
                type="message_delta",
                source_type="session.text.delta",
                session_id=None,
                data={"delta": "live text"},
                created_at="2026-12-05T04:00:01Z",
            )
        )

        payload = manager.messages(record.build_id)

        self.assertTrue(payload["live"])
        texts = [
            item["text"] for item in payload["timeline"] if item["kind"] == "text"
        ]
        self.assertIn("live text", texts)
        self.assertNotIn("old trace", texts)
        manager.shutdown()

    def test_messages_merges_trace_when_live_log_starts_mid_session(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        record = manager.start(self.target)
        workspace = Path(adapter.sessions[record.build_id].workspace.root)
        (workspace / "out" / "trace.json").write_text(
            json.dumps(
                {
                    "messages": [
                        {
                            "created_at": "2026-12-05T04:00:00Z",
                            "role": "assistant",
                            "text": "old trace",
                        }
                    ],
                    "reasoning": [],
                    "tools": [],
                }
            ),
            encoding="utf-8",
        )
        service = manager._service_for(record.build_id)
        service.events[record.build_id].append(
            HarnessEvent(
                type="message_delta",
                source_type="session.text.delta",
                session_id=None,
                data={"delta": "new turn"},
                created_at="2026-12-05T04:10:00Z",
            )
        )

        payload = manager.messages(record.build_id)

        texts = [
            item["text"]
            for item in payload["timeline"]
            if item["kind"] == "text" and item.get("role") != "user"
        ]
        self.assertEqual(texts, ["old trace", "new turn"])
        manager.shutdown()

    def test_build_timeline_merges_live_tool_input_and_output(self) -> None:
        from types import SimpleNamespace

        events = [
            SimpleNamespace(
                type="tool_started",
                data={"tool": "call_1", "call_id": "call_1"},
                created_at="2026-11-27T04:00:01Z",
            ),
            SimpleNamespace(
                type="tool_input",
                data={
                    "tool": "read",
                    "call_id": "call_1",
                    "input": {"path": "work/AGENTS.md"},
                    "change": {
                        "path": "work/AGENTS.md",
                        "additions": 0,
                        "deletions": 1,
                        "hunks": [],
                        "truncated": False,
                    },
                },
                created_at="2026-11-27T04:00:02Z",
            ),
            SimpleNamespace(
                type="tool_finished",
                data={
                    "tool": "read",
                    "call_id": "call_1",
                    "status": "success",
                    "output": "read ok",
                },
                created_at="2026-11-27T04:00:03Z",
            ),
        ]
        timeline, truncated = _live_timeline(events)
        self.assertFalse(truncated)
        self.assertEqual(len(timeline), 1)
        self.assertEqual(timeline[0]["name"], "read")
        self.assertEqual(timeline[0]["input"], {"path": "work/AGENTS.md"})
        self.assertEqual(timeline[0]["output"], "read ok")
        self.assertEqual(timeline[0]["status"], "success")
        self.assertEqual(timeline[0]["change"]["deletions"], 1)

    def test_build_timeline_keeps_names_when_input_arrives_before_started(self) -> None:
        from types import SimpleNamespace

        events = [
            SimpleNamespace(
                type="tool_input",
                data={"tool": "edit", "call_id": "call_1"},
                created_at="2026-12-02T04:46:26Z",
            ),
            SimpleNamespace(
                type="tool_input",
                data={
                    "tool": "call_1",
                    "call_id": "call_1",
                    "input": {"path": "out/plan/rule.yaml"},
                    "change": {
                        "path": "out/plan/rule.yaml",
                        "additions": 1,
                        "deletions": 1,
                        "hunks": [],
                        "truncated": False,
                    },
                },
                created_at="2026-12-02T04:46:27Z",
            ),
            SimpleNamespace(
                type="tool_started",
                data={"tool": "call_1", "call_id": "call_1"},
                created_at="2026-12-02T04:46:27Z",
            ),
            SimpleNamespace(
                type="tool_finished",
                data={
                    "tool": "call_1",
                    "call_id": "call_1",
                    "status": "success",
                    "output": "Edited ../out/plan/rule.yaml",
                },
                created_at="2026-12-02T04:46:27Z",
            ),
        ]
        timeline, truncated = _live_timeline(events)
        self.assertFalse(truncated)
        self.assertEqual(len(timeline), 1)
        self.assertEqual(timeline[0]["name"], "edit")
        self.assertEqual(timeline[0]["input"], {"path": "out/plan/rule.yaml"})
        self.assertEqual(timeline[0]["change"]["additions"], 1)
        self.assertEqual(timeline[0]["status"], "success")

    def test_build_timeline_keeps_authoritative_name_over_summarized_input(
        self,
    ) -> None:
        from types import SimpleNamespace

        events = [
            SimpleNamespace(
                type="tool_input",
                data={"tool": "edit", "call_id": "call_1"},
                created_at="2026-12-02T04:46:26Z",
            ),
            SimpleNamespace(
                type="tool_input",
                data={
                    "tool": "call_1",
                    "call_id": "call_1",
                    "input": {
                        "path": "out/plan/rule.yaml",
                        "oldString_chars": 454,
                        "newString_chars": 468,
                    },
                },
                created_at="2026-12-02T04:46:27Z",
            ),
            SimpleNamespace(
                type="tool_started",
                data={"tool": "call_1", "call_id": "call_1"},
                created_at="2026-12-02T04:46:27Z",
            ),
            SimpleNamespace(
                type="tool_finished",
                data={"tool": "call_1", "call_id": "call_1", "status": "success"},
                created_at="2026-12-02T04:46:27Z",
            ),
        ]
        timeline, truncated = _live_timeline(events)
        self.assertFalse(truncated)
        self.assertEqual(len(timeline), 1)
        self.assertEqual(timeline[0]["name"], "edit")
        self.assertEqual(timeline[0]["status"], "success")

    def test_build_timeline_keeps_write_preview_from_early_input(self) -> None:
        from types import SimpleNamespace

        write = {
            "path": "work/fetch.py",
            "content": "import requests\nprint('ok')\n",
            "line_count": 2,
            "truncated": False,
        }
        events = [
            SimpleNamespace(
                type="tool_input",
                data={"tool": "write", "call_id": "call_1"},
                created_at="2026-12-02T04:46:26Z",
            ),
            SimpleNamespace(
                type="tool_input",
                data={
                    "tool": "call_1",
                    "call_id": "call_1",
                    "input": {"path": "work/fetch.py", "content_chars": 29},
                    "write": write,
                },
                created_at="2026-12-02T04:46:27Z",
            ),
            SimpleNamespace(
                type="tool_started",
                data={"tool": "call_1", "call_id": "call_1"},
                created_at="2026-12-02T04:46:27Z",
            ),
            SimpleNamespace(
                type="tool_finished",
                data={
                    "tool": "call_1",
                    "call_id": "call_1",
                    "status": "success",
                },
                created_at="2026-12-02T04:46:27Z",
            ),
        ]
        timeline, truncated = _live_timeline(events)
        self.assertFalse(truncated)
        self.assertEqual(len(timeline), 1)
        self.assertEqual(timeline[0]["name"], "write")
        self.assertEqual(timeline[0]["write"]["path"], "work/fetch.py")
        self.assertIn("import requests", timeline[0]["write"]["content"])

    def test_write_budget_omits_oldest_previews(self) -> None:
        def write(path: str, text: str) -> dict[str, Any]:
            return {
                "path": path,
                "content": text,
                "line_count": 1,
                "truncated": False,
            }

        entries = [
            {"kind": "tool", "write": write("old.py", "x" * 400)},
            {"kind": "tool", "write": write("new.py", "y" * 400)},
        ]
        budget = _write_size(entries[0]["write"]) + _write_size(entries[1]["write"])
        _apply_write_budget(entries, budget=budget)
        self.assertFalse(entries[0]["write"].get("omitted"))
        self.assertFalse(entries[1]["write"].get("omitted"))

        _apply_write_budget(entries, budget=_write_size(entries[1]["write"]))
        self.assertTrue(entries[0]["write"]["omitted"])
        self.assertEqual(entries[0]["write"]["content"], "")
        self.assertFalse(entries[1]["write"].get("omitted"))

        _apply_write_budget(entries, budget=0)
        self.assertTrue(entries[0]["write"]["omitted"])
        self.assertTrue(entries[1]["write"]["omitted"])

    def test_change_budget_degrades_oldest_changes_first(self) -> None:
        def change(path: str, text: str) -> dict[str, Any]:
            return {
                "path": path,
                "additions": 1,
                "deletions": 1,
                "hunks": [
                    {
                        "header": "@@ -1 +1 @@",
                        "lines": [
                            {
                                "type": "add",
                                "old_line": None,
                                "new_line": 1,
                                "text": text,
                            }
                        ],
                    }
                ],
                "truncated": False,
            }

        entries = [
            {"kind": "tool", "change": change("old.yaml", "x" * 400)},
            {"kind": "tool", "change": change("new.yaml", "y" * 400)},
        ]
        old_summary = {**entries[0]["change"], "hunks": [], "truncated": True}
        budget = _change_size(old_summary) + _change_size(entries[1]["change"])
        _apply_change_budget(entries, budget=budget)
        self.assertEqual(entries[0]["change"]["hunks"], [])
        self.assertTrue(entries[0]["change"]["truncated"])
        self.assertEqual(entries[0]["change"]["additions"], 1)
        self.assertEqual(len(entries[1]["change"]["hunks"]), 1)

        _apply_change_budget(entries, budget=0)
        self.assertNotIn("change", entries[0])
        self.assertNotIn("change", entries[1])

    def test_build_timeline_deduplicates_final_reasoning_event(self) -> None:
        from types import SimpleNamespace

        events = [
            SimpleNamespace(
                type="reasoning",
                data={"delta": "first "},
                created_at="2026-11-25T04:00:01Z",
            ),
            SimpleNamespace(
                type="reasoning",
                data={"delta": "second"},
                created_at="2026-11-25T04:00:02Z",
            ),
            SimpleNamespace(
                type="reasoning",
                data={"delta": "first second"},
                created_at="2026-11-25T04:00:02Z",
            ),
            SimpleNamespace(
                type="tool_started",
                data={"tool": "read"},
                created_at="2026-11-25T04:00:03Z",
            ),
        ]
        timeline, truncated = _live_timeline(events)
        self.assertFalse(truncated)
        self.assertEqual([item["kind"] for item in timeline], ["reasoning", "tool"])
        self.assertEqual(timeline[0]["text"], "first second")








    def test_reconcile_finalizes_finished_agent_workspace_without_prompt(self) -> None:
        workspace = self.root / "out" / "builds" / "build-finished"
        plan = workspace / "out" / "plan"
        plan.mkdir(parents=True)
        (plan / "rule.yaml").write_text(
            yaml.safe_dump(rule_payload(), allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        (workspace / "out" / "result.json").write_text(
            json.dumps(
                {
                    "build_id": "build-finished",
                    "state": "FINISHED",
                    "outcome": "succeeded",
                }
            ),
            encoding="utf-8",
        )
        (workspace / "out" / "session.ndjson").write_text(
            json.dumps(
                {
                    "type": "finished",
                    "source_type": "session.execution.succeeded",
                    "session_id": "ses_finished",
                    "data": {"outcome": "succeeded"},
                    "created_at": utc_now(),
                }
            )
            + "\n",
            encoding="utf-8",
        )
        self.store.create_workbench_task(
            WorkbenchNode(
                node_id="n-finished",
                node_type="task",
                name="example.fr",
                created_at=utc_now(),
                updated_at=utc_now(),
            ),
            WorkbenchTaskDef(
                node_id="n-finished",
                input_url="https://example.fr/",
                domain="example.fr",
                site_key="example.fr",
                rule_id="example-fr-build",
                rule_version="",
                rule_path="",
                task_type="product",
                collection_mode="formal",
                created_at=utc_now(),
                updated_at=utc_now(),
            ),
        )
        self.store.create_build(
            BuildRecord(
                build_id="build-finished",
                site_key="example.fr",
                state="VALIDATING",
                session_id="ses_finished",
                workspace=str(workspace),
                origin_task_id="n-finished",
            )
        )
        calls: list[str] = []

        def validator(
            rule_path: Path,
            work_dir: Path,
            max_products: int,
            max_seconds: int,
            proxy: str | None = None,
            **_: Any,
        ) -> dict[str, Any]:
            calls.append(str(rule_path))
            return {
                "counts": {"valid_products": 2, "failed_products": 0},
                "outcome": "COMPLETED",
                "stop_reason": "NATURAL_END",
                "currencies": {"EUR": 2},
            }

        adapter = FakeBuildAdapter(self.root)
        manager = self._manager(adapter, validator=validator)
        interrupted = manager.reconcile()
        self.assertEqual(interrupted, [])
        deadline = time.monotonic() + 10
        record = self.store.get_build("build-finished")
        while time.monotonic() < deadline:
            record = self.store.get_build("build-finished")
            if record is not None and record.state == "FINISHED":
                break
            time.sleep(0.05)
        assert record is not None
        self.assertEqual(record.state, "FINISHED")
        self.assertEqual(record.outcome, "succeeded", record.error)
        self.assertIsNone(record.error_class)
        self.assertEqual(len(calls), 1)
        self.assertEqual(adapter.prompts, [])
        self.assertTrue(list(self.rules.rglob("*.yaml")))



    def test_summary_returns_list_fields_without_heavy_payload(self) -> None:
        self.store.create_build(
            BuildRecord(
                build_id="build-summary",
                site_key="example.fr",
                state="FINISHED",
                outcome="succeeded",
                rule_id="rule-summary",
                rule_version="2026.12.05-1",
                validation={
                    "status": "PASSED",
                    "candidate_smoke": {"valid_products": 6},
                    "regression": {"checked": 6},
                },
                created_at="2026-12-05T10:00:00Z",
                updated_at="2026-12-05T10:05:00Z",
                started_at="2026-12-05T10:00:01Z",
                finished_at="2026-12-05T10:05:00Z",
            )
        )
        manager = self._manager(FakeBuildAdapter(self.root))
        summary = manager.summary("build-summary")

        self.assertEqual(summary["state"], "FINISHED")
        self.assertEqual(summary["outcome"], "succeeded")
        self.assertEqual(summary["validation"], {"status": "PASSED"})
        self.assertEqual(summary["rule"]["rule_id"], "rule-summary")
        self.assertNotIn("events", summary)
        self.assertNotIn("repairs", summary)
        self.assertNotIn("pending_permissions", summary)
        self.assertNotIn("candidate_smoke", summary["validation"])

    def test_display_status_and_build_views_show_host_validation(self) -> None:
        record = BuildRecord(build_id="build-live", site_key="example.fr", state="RUNNING")
        self.store.create_build(record)
        manager = self._manager(FakeBuildAdapter(self.root))
        session = BuildSession(
            build_id=record.build_id,
            state="FINISHED",
            outcome="succeeded",
            workspace=BuildWorkspace(root=self.root, build_id=record.build_id),
        )
        with mock.patch.object(manager, "_session", return_value=session):
            self.assertEqual(manager.display_status(record), ("VALIDATING", None))
            for view in (manager.summary, manager.describe):
                payload = view(record.build_id)
                self.assertEqual(payload["state"], "VALIDATING")
                self.assertIsNone(payload["outcome"])

    def test_reconcile_marks_session_backed_build_interrupted(self) -> None:
        workspace = self.root / "out" / "builds" / "build-resumable"
        (workspace / "out").mkdir(parents=True)
        self.store.create_build(
            BuildRecord(
                build_id="build-resumable",
                site_key="example.fr",
                state="RUNNING",
                session_id="ses_resumable",
                workspace=str(workspace),
            )
        )
        adapter = FakeBuildAdapter(self.root)
        manager = self._manager(adapter)
        interrupted = manager.reconcile()
        self.assertEqual(interrupted, ["build-resumable"])
        record = self.store.get_build("build-resumable")
        assert record is not None
        self.assertEqual(record.state, "FINISHED")
        self.assertEqual(record.outcome, "interrupted")
        self.assertEqual(record.error_class, "service_restart")
        self.assertIn("会话已保留", record.error or "")
        described = manager.describe("build-resumable")
        self.assertTrue(described["recoverable"])



    def test_effective_target_resolution_defaults_and_explicit_overrides(self) -> None:
        from ecom_crawler.runtime.target import resolve_effective_target

        france = resolve_effective_target(country="FR")
        self.assertEqual(
            (france.market, france.locale, france.currency),
            ("FR", "fr-FR", "EUR"),
        )
        self.assertEqual(
            (france.market_source, france.locale_source),
            ("country_default", "market_default"),
        )
        britain = resolve_effective_target(country="gb")
        self.assertEqual(
            (britain.market, britain.locale, britain.currency),
            ("GB", "en-GB", "GBP"),
        )
        explicit = resolve_effective_target(
            country="FR", language="en-US", market="DE"
        )
        self.assertEqual(
            (explicit.market, explicit.locale, explicit.currency),
            ("DE", "en-US", "EUR"),
        )
        self.assertEqual(
            (explicit.market_source, explicit.locale_source),
            ("explicit", "explicit"),
        )
        market_only = resolve_effective_target(market="it")
        self.assertEqual(
            (market_only.market, market_only.locale, market_only.currency),
            ("IT", "it-IT", "EUR"),
        )

    def test_effective_target_resolution_does_not_guess_multilingual_or_unknown(self) -> None:
        from ecom_crawler.runtime.target import resolve_effective_target

        belgium = resolve_effective_target(country="BE")
        self.assertEqual(
            (belgium.market, belgium.locale, belgium.currency),
            ("BE", None, "EUR"),
        )
        self.assertTrue(belgium.locale_by_site)
        self.assertEqual(belgium.locale_source, "site")
        canada = resolve_effective_target(country="CA")
        self.assertEqual(
            (canada.market, canada.locale, canada.currency),
            ("CA", None, "CAD"),
        )
        self.assertTrue(canada.locale_by_site)
        unknown = resolve_effective_target(country="CH")
        self.assertEqual(
            (unknown.market, unknown.locale, unknown.currency),
            (None, None, None),
        )
        self.assertTrue(unknown.market_by_site)
        self.assertTrue(unknown.locale_by_site)
        explicit_unknown_market = resolve_effective_target(
            country="CH", market="CH"
        )
        self.assertEqual(explicit_unknown_market.market, "CH")
        self.assertIsNone(explicit_unknown_market.locale)
        self.assertIsNone(explicit_unknown_market.currency)
        self.assertTrue(explicit_unknown_market.locale_by_site)
        empty = resolve_effective_target()
        self.assertEqual(
            (empty.market, empty.locale, empty.currency),
            (None, None, None),
        )
        self.assertTrue(empty.market_by_site)
        self.assertTrue(empty.locale_by_site)

    def test_build_snapshot_freezes_inflight_target_and_skips_changed_auto_collect(self) -> None:
        gate = threading.Event()
        adapter = FakeBuildAdapter(
            self.root, gate=gate, rule_payloads=[listing_rule_payload()]
        )
        manager = self._manager(adapter, activation_mode="manual")
        with self._client(manager) as client:
            node_id = self._create_task(client, collection_mode="sample")
            started = self._start_task(client, node_id)
            self.assertEqual(started.status_code, 202, started.text)
            build_id = started.json()["build"]["build_id"]
            self.store.update_workbench_task(
                node_id,
                utc_now(),
                country="DE",
                language="de-DE",
                market="DE",
            )
            gate.set()
            result = self._wait_ready(client, build_id)
            self.assertEqual(result["outcome"], "succeeded", result.get("error"))
            build = self.store.get_build(build_id)
            assert build is not None
            snapshot = build.request["target_snapshot"]
            self.assertEqual(snapshot["market"], "FR")
            self.assertEqual(snapshot["locale"], "fr-FR")
            self.assertEqual(snapshot["currency"], "EUR")
            self.assertEqual(snapshot["input"]["market"], "FR")
            self.assertEqual(build.validation["market"], "FR")
            self.assertEqual(build.validation["locale"], "fr-FR")
            self.assertEqual(build.validation["currency"], "EUR")
            auto_collect = build.validation["auto_collect"]
            self.assertEqual(auto_collect["status"], "skipped")
            self.assertIn("task target changed", auto_collect["reason"])
            runs = [
                run
                for run in self.store.list_workbench_task_runs()
                if run.node_id == node_id
            ]
            self.assertEqual(runs, [])
            frozen = manager.target_for_record(build)
            effective = manager._effective_for(frozen)
            self.assertEqual((effective.market, effective.locale), ("FR", "fr-FR"))
            workspace = Path(build.workspace or "")
            task_payload = json.loads(
                (workspace / "input" / "build-task.json").read_text(encoding="utf-8")
            )
            self.assertEqual(task_payload["site"]["market"], "FR")
            self.assertEqual(task_payload["site"]["locale"], "fr-FR")
            brief = (workspace / "input" / "build-brief.md").read_text(
                encoding="utf-8"
            )
            self.assertIn("Task market: `FR`", brief)
            self.assertIn("Task language: `fr-FR`", brief)
            self.assertNotIn("UNKNOWN", brief)
            self.assertNotIn("en-US", brief)
        manager.shutdown()

    def test_build_validation_rejects_rule_locale_mismatch(self) -> None:
        payload = rule_payload()
        payload["site"]["locale"] = "en-GB"
        adapter = FakeBuildAdapter(self.root, rule_payloads=[payload])
        manager = self._manager(adapter)
        record = manager.start(self.target)
        current = self._wait_for_finished_build(record.build_id)
        self.assertEqual(current.outcome, "failed")
        self.assertIn("rule locale en-GB", current.error or "")
        self.assertIn("fr-FR", current.error or "")
        manager.shutdown()

    def test_build_validation_rejects_rule_currency_mismatch(self) -> None:
        payload = rule_payload()
        payload["site"]["currency"] = "USD"
        adapter = FakeBuildAdapter(self.root, rule_payloads=[payload])
        manager = self._manager(adapter)
        record = manager.start(self.target)
        current = self._wait_for_finished_build(record.build_id)
        self.assertEqual(current.outcome, "failed")
        self.assertIn("rule currency USD", current.error or "")
        self.assertIn("EUR", current.error or "")
        manager.shutdown()

    def test_build_validation_records_rule_target_when_task_target_is_unset(self) -> None:
        self.store.update_workbench_task(
            self.node_id,
            utc_now(),
            country=None,
            language=None,
            market=None,
        )
        definition = self.store.get_workbench_task_def(self.node_id)
        assert definition is not None
        target = BuildTarget.from_workbench_definition(definition)
        target.collection_mode = None
        adapter = FakeBuildAdapter(self.root)
        manager = self._manager(adapter)
        record = manager.start(target)
        current = self._wait_for_finished_build(record.build_id)
        self.assertEqual(current.outcome, "succeeded", current.error)
        snapshot = current.request["target_snapshot"]
        self.assertIsNone(snapshot["market"])
        self.assertIsNone(snapshot["locale"])
        self.assertTrue(snapshot["market_by_site"])
        self.assertTrue(snapshot["locale_by_site"])
        self.assertEqual(current.validation["market"], "FR")
        self.assertEqual(current.validation["locale"], "fr-FR")
        self.assertEqual(current.validation["currency"], "EUR")
        workspace = Path(current.workspace or "")
        task_payload = json.loads(
            (workspace / "input" / "build-task.json").read_text(encoding="utf-8")
        )
        self.assertIsNone(task_payload["site"]["market"])
        self.assertIsNone(task_payload["site"]["locale"])
        brief = (workspace / "input" / "build-brief.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("determined from the site", brief)
        self.assertNotIn("UNKNOWN", brief)
        self.assertNotIn("en-US", brief)
        manager.shutdown()

    def test_task_onboarding_creates_mapped_run_and_rule(self) -> None:
        adapter = FakeBuildAdapter(self.root, rule_payloads=[listing_rule_payload()])
        with mock.patch.dict(
            os.environ,
            {
                "ECOM_BUILD_MAX_INPUT_TOKENS": "230000",
                "ECOM_BUILD_MAX_OUTPUT_TOKENS": "45000",
            },
        ):
            manager = self._manager(adapter, activation_mode="manual")
        with self._client(manager) as client:
            node_id = self._create_task(client, collection_mode="sample")
            started = self._start_task(client, node_id)
            self.assertEqual(started.status_code, 202, started.text)
            build_id = started.json()["build"]["build_id"]
            result = self._wait_ready(client, build_id)
            self.assertEqual(result["outcome"], "succeeded", result.get("error"))

            build = self.store.get_build(build_id)
            self.assertIsNotNone(build)
            assert build is not None
            self.assertTrue(
                (
                    Path(build.workspace)
                    / "out"
                    / "evidence"
                    / "agent-efficiency.json"
                ).is_file()
            )
            self.assertEqual(build.validation["auto_collect"]["status"], "created")
            self.assertEqual(build.validation["auto_collect"]["node_id"], node_id)
            self.assertEqual(build.request["max_input_tokens"], 230000)
            self.assertEqual(build.request["max_output_tokens"], 45000)

            runs = [
                run
                for run in self.store.list_workbench_task_runs()
                if run.node_id == node_id
            ]
            self.assertEqual(len(runs), 1)
            self.assertRegex(
                runs[0].task_id,
                r"^web-example\.fr-\d{8}-\d{6}-[0-9a-f]{6}$",
            )
            task = self.store.get_task(runs[0].task_id)
            self.assertIsNotNone(task)
            assert task is not None
            self.assertEqual(task.state, "QUEUED")
            self.assertEqual(task.input["collection_mode"], "sample")
            definition = self.store.get_workbench_task_def(node_id)
            self.assertIsNotNone(definition)
            assert definition is not None
            self.assertTrue(definition.rule_id)
            self.assertTrue(definition.rule_version)
            self.assertTrue(definition.rule_path)

    def test_onboarding_auto_collect_uses_task_limits_and_browser_assist(self) -> None:
        adapter = FakeBuildAdapter(self.root, rule_payloads=[listing_rule_payload()])
        manager = self._manager(adapter, activation_mode="manual")
        with self._client(manager) as client:
            node_id = self._create_task(
                client,
                collection_mode="sample",
                browser_assist=True,
                limits={
                    "max_urls": 7,
                    "max_products": 4,
                    "max_seconds": 33,
                    "max_attempts": 3,
                    "concurrency": 2,
                    "per_domain_rps": 0.5,
                    "delay_ms": 250,
                    "max_navigation": 5,
                },
            )
            started = self._start_task(client, node_id)
            self.assertEqual(started.status_code, 202, started.text)
            build_id = started.json()["build"]["build_id"]
            result = self._wait_ready(client, build_id)
            self.assertEqual(result["outcome"], "succeeded", result.get("error"))

            build = self.store.get_build(build_id)
            self.assertIsNotNone(build)
            assert build is not None
            self.assertEqual(build.validation["auto_collect"]["status"], "created")
            runs = [
                run
                for run in self.store.list_workbench_task_runs()
                if run.node_id == node_id
            ]
            self.assertEqual(len(runs), 1)
            task = self.store.get_task(runs[0].task_id)
            self.assertIsNotNone(task)
            assert task is not None
            self.assertEqual(task.market, "FR")
            self.assertEqual(task.input.get("market"), "FR")
            self.assertEqual(task.input.get("locale"), "fr-FR")
            self.assertEqual(task.limits["max_urls"], 7)
            self.assertEqual(task.limits["max_products"], 4)
            self.assertEqual(task.limits["max_seconds"], 33)
            self.assertEqual(task.limits["max_attempts"], 3)
            self.assertEqual(task.limits["max_navigation"], 5)
            self.assertEqual(
                task.limits["concurrency"],
                {"navigation": 2, "product": 2},
            )
            self.assertEqual(task.limits["fetch_delay_ms"], 250)
            self.assertEqual(task.input["rate_policy"]["concurrency"], 2)
            self.assertEqual(task.input["rate_policy"]["per_domain_rps"], 0.5)
            self.assertEqual(task.input["rate_policy"]["delay_ms"], 250)
            self.assertIs(task.input["browser_assist"], True)
            connection = sqlite3.connect(self.root / "tasks.db")
            try:
                row = connection.execute(
                    "SELECT request_json FROM task_requests WHERE request_id = ?",
                    (f"auto-{build_id}",),
                ).fetchone()
            finally:
                connection.close()
            self.assertIsNotNone(row)
            request_payload = json.loads(str(row[0]))
            self.assertEqual(request_payload["market"], "FR")
            self.assertEqual(request_payload["locale"], "fr-FR")
            self.assertEqual(request_payload["limits"], task.limits)
            self.assertEqual(request_payload["rate_policy"], task.input["rate_policy"])
            self.assertIs(request_payload["browser_assist"], True)
            self.assertEqual(request_payload["collection_mode"], "sample")

    def test_formal_onboarding_auto_collect_uses_confirmable_limits(self) -> None:
        adapter = FakeBuildAdapter(self.root, rule_payloads=[listing_rule_payload()])
        manager = self._manager(adapter, activation_mode="manual")
        with self._client(manager) as client:
            node_id = self._create_task(
                client,
                collection_mode="formal",
                limits={
                    "max_urls": 12,
                    "max_products": 5,
                    "max_seconds": 90,
                },
            )
            started = self._start_task(client, node_id)
            self.assertEqual(started.status_code, 202, started.text)
            build_id = started.json()["build"]["build_id"]
            result = self._wait_ready(client, build_id)
            self.assertEqual(result["outcome"], "succeeded", result.get("error"))
            build = self.store.get_build(build_id)
            self.assertIsNotNone(build)
            assert build is not None
            self.assertEqual(build.validation["auto_collect"]["status"], "created")
            runs = [
                run
                for run in self.store.list_workbench_task_runs()
                if run.node_id == node_id
            ]
            self.assertEqual(len(runs), 1)
            task = self.store.get_task(runs[0].task_id)
            self.assertIsNotNone(task)
            assert task is not None
            self.assertEqual(task.limits["max_urls"], 12)
            self.assertEqual(task.limits["max_products"], 5)
            self.assertEqual(task.limits["max_seconds"], 90)
            self.assertEqual(task.input["collection_mode"], "formal")
            self.assertIs(task.input["browser_assist"], False)

    def test_formal_onboarding_auto_collect_skips_unset_limits(self) -> None:
        adapter = FakeBuildAdapter(self.root, rule_payloads=[listing_rule_payload()])
        manager = self._manager(adapter, activation_mode="manual")
        with self._client(manager) as client:
            node_id = self._create_task(client, collection_mode="formal")
            started = self._start_task(client, node_id)
            self.assertEqual(started.status_code, 202, started.text)
            build_id = started.json()["build"]["build_id"]
            result = self._wait_ready(client, build_id)
            self.assertEqual(result["outcome"], "succeeded", result.get("error"))
            build = self.store.get_build(build_id)
            self.assertIsNotNone(build)
            assert build is not None
            auto_collect = build.validation["auto_collect"]
            self.assertEqual(auto_collect["status"], "skipped")
            self.assertIn("unset limits", auto_collect["reason"])
            runs = [
                run
                for run in self.store.list_workbench_task_runs()
                if run.node_id == node_id
            ]
            self.assertEqual(runs, [])

    def test_onboarding_auto_collect_skips_headful_rule_without_current_permission(
        self,
    ) -> None:
        gate = threading.Event()
        adapter = FakeBuildAdapter(
            self.root,
            gate=gate,
            rule_payloads=[headful_listing_rule_payload()],
        )
        manager = self._manager(adapter, activation_mode="manual")
        with self._client(manager) as client:
            node_id = self._create_task(
                client,
                collection_mode="sample",
                browser_assist=True,
            )
            started = self._start_task(client, node_id)
            self.assertEqual(started.status_code, 202, started.text)
            build_id = started.json()["build"]["build_id"]
            self.store.update_workbench_task(
                node_id,
                utc_now(),
                browser_assist=False,
            )
            gate.set()
            result = self._wait_ready(client, build_id)
            self.assertEqual(result["outcome"], "succeeded", result.get("error"))
            build = self.store.get_build(build_id)
            self.assertIsNotNone(build)
            assert build is not None
            self.assertTrue(build.request.get("build_assist"))
            auto_collect = build.validation["auto_collect"]
            self.assertEqual(auto_collect["status"], "skipped")
            self.assertIn("headful", auto_collect["reason"])
            runs = [
                run
                for run in self.store.list_workbench_task_runs()
                if run.node_id == node_id
            ]
            self.assertEqual(runs, [])

    def test_formal_onboarding_rejects_sample_only_rule(self) -> None:
        manager = self._manager(FakeBuildAdapter(self.root))
        with self._client(manager) as client:
            node_id = self._create_task(client, collection_mode="formal")
            started = self._start_task(client, node_id)
            self.assertEqual(started.status_code, 202, started.text)
            build_id = started.json()["build"]["build_id"]
            result = self._wait_ready(client, build_id)
            self.assertEqual(result["outcome"], "failed")
            self.assertIn("entry_links alone", result["error"])
            self.assertEqual(
                [
                    run
                    for run in self.store.list_workbench_task_runs()
                    if run.node_id == node_id
                ],
                [],
            )


    def test_rebuild_reuses_build_budget_and_is_idempotent(self) -> None:
        adapter = FakeBuildAdapter(
            self.root,
            rule_payloads=[
                rule_payload(version="2026.11.23-1"),
                rule_payload(version="2026.11.23-2"),
            ],
        )
        manager = self._manager(adapter, max_repair_rounds=1)
        with self._client(manager) as client:
            record = manager.start(
                self.target,
                max_products=2,
                max_seconds=60,
                max_total_seconds=120,
                archive_mode="sample",
            )
            first = self._wait_ready(client, record.build_id)
            self.assertEqual(first["outcome"], "succeeded", first.get("error"))

            rebuilt = client.post(
                f"/api/builds/{record.build_id}/rebuild",
                json={"request_id": "rebuild-idempotent"},
                headers=CLIENT_HEADERS,
            )
            self.assertEqual(rebuilt.status_code, 202, rebuilt.text)
            rebuilt_id = rebuilt.json()["build"]["build_id"]
            self.assertNotEqual(rebuilt_id, record.build_id)
            rebuilt_record = self.store.get_build(rebuilt_id)
            self.assertIsNotNone(rebuilt_record)
            assert rebuilt_record is not None
            self.assertEqual(rebuilt_record.mode, "repair")
            self.assertEqual(rebuilt_record.request["max_products"], 2)
            self.assertEqual(rebuilt_record.request["max_total_seconds"], 120)
            self.assertEqual(rebuilt_record.request["archive"]["mode"], "sample")

            duplicate = client.post(
                f"/api/builds/{record.build_id}/rebuild",
                json={"request_id": "rebuild-idempotent"},
                headers=CLIENT_HEADERS,
            )
            self.assertEqual(duplicate.status_code, 202, duplicate.text)
            self.assertEqual(duplicate.json()["build"]["build_id"], rebuilt_id)

            second = self._wait_ready(client, rebuilt_id)
            self.assertEqual(second["outcome"], "succeeded", second.get("error"))

    def test_rebuild_uses_the_current_task_proxy(self) -> None:
        adapter = FakeBuildAdapter(
            self.root,
            rule_payloads=[
                rule_payload(version="2026.11.23-1"),
                rule_payload(version="2026.11.23-2"),
            ],
        )
        manager = self._manager(adapter, max_repair_rounds=1)
        with self._client(manager) as client:
            class HealthyProxyMonitor:
                def proxy_health(self, url: str, **kwargs: object) -> dict[str, object]:
                    return {
                        "ok": True,
                        "url": url,
                        "host": "127.0.0.1",
                        "port": 17397,
                        "error": "",
                        "latency_ms": 0,
                        "instance": None,
                    }

                def require_proxy_health(
                    self, url: str, **kwargs: object
                ) -> dict[str, object]:
                    return self.proxy_health(url)

                def unhealthy_message(self, health: dict[str, object]) -> str:
                    return "代理入口不可达"

            client.app.state.proxy_monitor = HealthyProxyMonitor()  # type: ignore[union-attr]
            record = manager.start(self.target)
            first = self._wait_ready(client, record.build_id)
            self.assertEqual(first["outcome"], "succeeded", first.get("error"))
            self.store.update_workbench_task(
                self.node_id,
                utc_now(),
                proxy="http://127.0.0.1:17397",
            )
            self.store.update_build(record.build_id, proxy="http://127.0.0.1:7890")

            rebuilt = client.post(
                f"/api/builds/{record.build_id}/rebuild",
                json={"request_id": "rebuild-task-proxy"},
                headers=CLIENT_HEADERS,
            )
            self.assertEqual(rebuilt.status_code, 202, rebuilt.text)
            rebuilt_id = rebuilt.json()["build"]["build_id"]
            rebuilt_record = self.store.get_build(rebuilt_id)
            self.assertIsNotNone(rebuilt_record)
            assert rebuilt_record is not None
            self.assertEqual(rebuilt_record.proxy, "http://127.0.0.1:17397")
            self._wait_ready(client, rebuilt_id)

    def test_rewrite_can_request_full_catalog_scope(self) -> None:
        full_rule = rule_payload(version="2026.11.23-2")
        full_rule["discovery"]["sources"] = [
            {
                "type": "listing",
                "url": "https://example.fr/products",
                "product_link_selector": "a.product",
            }
        ]
        adapter = FakeBuildAdapter(
            self.root,
            rule_payloads=[
                rule_payload(version="2026.11.23-1"),
                full_rule,
            ],
        )
        manager = self._manager(adapter)
        with self._client(manager) as client:
            record = manager.start(self.target)
            self._wait_ready(client, record.build_id)
            rewritten = client.post(
                f"/api/builds/{record.build_id}/rewrite",
                json={
                    "request_id": "rewrite-full-scope",
                    "catalog_scope": "full",
                    "catalog_products": 6596,
                },
                headers=CLIENT_HEADERS,
            )
            self.assertEqual(rewritten.status_code, 202, rewritten.text)
            rewrite_id = rewritten.json()["build"]["build_id"]
            rewritten_record = self.store.get_build(rewrite_id)
            self.assertIsNotNone(rewritten_record)
            assert rewritten_record is not None
            self.assertEqual(
                rewritten_record.request["catalog"]["catalog_scope"], "full"
            )
            self.assertEqual(
                rewritten_record.request["catalog"]["catalog_products"], 6596
            )
            result = self._wait_ready(client, rewrite_id)
            self.assertEqual(result["outcome"], "succeeded", result.get("error"))

    def test_rewrite_creates_candidate_without_changing_active_rule(self) -> None:
        adapter = FakeBuildAdapter(
            self.root,
            rule_payloads=[
                rule_payload(version="2026.11.23-1"),
                rule_payload(version="2026.11.23-2"),
            ],
        )
        manager = self._manager(adapter)
        with self._client(manager) as client:
            record = manager.start(self.target)
            first = self._wait_ready(client, record.build_id)
            self.assertEqual(first["outcome"], "succeeded", first.get("error"))

            rewritten = client.post(
                f"/api/builds/{record.build_id}/rewrite",
                json={"request_id": "rewrite-idempotent"},
                headers=CLIENT_HEADERS,
            )
            self.assertEqual(rewritten.status_code, 202, rewritten.text)
            rewrite = rewritten.json()["build"]
            self.assertEqual(rewrite["mode"], "rebuild")
            rewrite_id = rewrite["build_id"]
            self.assertNotEqual(rewrite_id, record.build_id)

            duplicate = client.post(
                f"/api/builds/{record.build_id}/rewrite",
                json={"request_id": "rewrite-idempotent"},
                headers=CLIENT_HEADERS,
            )
            self.assertEqual(duplicate.status_code, 202, duplicate.text)
            self.assertEqual(duplicate.json()["build"]["build_id"], rewrite_id)

            rewrite_record = self.store.get_build(rewrite_id)
            self.assertIsNotNone(rewrite_record)
            assert rewrite_record is not None
            self.assertEqual(rewrite_record.mode, "rebuild")
            self.assertEqual(rewrite_record.source_rule_version, "2026.11.23-1")
            self.assertTrue(rewrite_record.request["rewrite"])

            result = self._wait_ready(client, rewrite_id)
            self.assertEqual(result["outcome"], "succeeded", result.get("error"))
            self.assertIn("rebuild-brief.md", adapter.prompts[-1][1])
            workspace = Path(adapter.sessions[rewrite_id].workspace.root)
            self.assertTrue((workspace / "input" / "existing-rule.yaml").is_file())
            self.assertTrue((workspace / "input" / "rebuild-brief.md").is_file())

            definition = self.store.get_workbench_task_def(self.node_id)
            self.assertIsNotNone(definition)
            assert definition is not None
            self.assertEqual(definition.rule_version, "2026.11.23-1")
            candidate = self.store.get_rule_version(
                "task-n-example", "2026.11.23-2"
            )
            self.assertIsNotNone(candidate)
            assert candidate is not None
            self.assertEqual(candidate.status, "candidate")

    def test_repair_publishes_candidate_without_changing_task_rule(self) -> None:
        adapter = FakeBuildAdapter(
            self.root,
            rule_payloads=[
                rule_payload(version="2026.11.23-1"),
                rule_payload(version="2026.11.23-2"),
            ],
        )
        manager = self._manager(adapter)
        with self._client(manager) as client:
            first = manager.start(self.target)
            self._wait_ready(client, first.build_id)
            updated = self.store.get_workbench_task_def(self.node_id)
            self.assertIsNotNone(updated)
            assert updated is not None
            target = BuildTarget.from_workbench_definition(updated)
            target.collection_mode = None
            repair = manager.repair(
                target,
                reason="description only contains composition",
                origin_task_id=self.node_id,
            )
            repair_brief = (
                Path(adapter.sessions[repair.build_id].workspace.root)
                / "input"
                / "repair-brief.md"
            ).read_text(encoding="utf-8")
            self.assertIn("add or replace discovery", repair_brief)
            self.assertIn("Do not crawl the whole", repair_brief)
            self.assertNotIn("Do not enumerate the whole catalog again", repair_brief)
            result = self._wait_ready(client, repair.build_id)
            self.assertEqual(result["outcome"], "succeeded", result.get("error"))
            definition = self.store.get_workbench_task_def(self.node_id)
            self.assertIsNotNone(definition)
            assert definition is not None
            self.assertEqual(definition.rule_version, "2026.11.23-1")
            candidate = self.store.get_rule_version(
                "task-n-example", "2026.11.23-2"
            )
            self.assertIsNotNone(candidate)
            assert candidate is not None
            self.assertEqual(candidate.status, "candidate")

    def test_repair_candidate_preserves_feedback_and_activation_lineage(
        self,
    ) -> None:
        adapter = FakeBuildAdapter(
            self.root,
            rule_payloads=[
                rule_payload(version="2026.11.23-1"),
                rule_payload(version="2026.11.23-3"),
            ],
        )
        manager = self._manager(adapter, max_repair_rounds=0)
        with self._client(manager) as client:
            record = manager.start(self.target, origin_task_id=self.node_id)
            first = self._wait_ready(client, record.build_id)
            self.assertEqual(first["outcome"], "succeeded", first.get("error"))
            definition = self.store.get_workbench_task_def(self.node_id)
            assert definition is not None
            original_version = definition.rule_version
            self.assertTrue(original_version)

            started = client.post(
                f"/api/workbench/tasks/{self.node_id}/start",
                json={"acknowledge_unlimited": True},
            )
            self.assertEqual(started.status_code, 202, started.text)
            run_id = started.json()["task"]["task_id"]
            self.store.update_task(run_id, state="FINISHED", outcome="COMPLETED")
            created = client.post(
                f"/api/tasks/{run_id}/feedback",
                json={
                    "request_id": "candidate-continuation-feedback",
                    "category": "OTHER",
                    "expectation": "continue from the failed candidate",
                },
            )
            self.assertEqual(created.status_code, 201, created.text)
            feedback_id = created.json()["feedback"]["feedback_id"]

            failed_version = "2026.11.23-2"
            failed_payload = rule_payload(
                rule_id=definition.rule_id, version=failed_version
            )
            failed_rule = (
                self.rules / "tasks" / self.node_id / f"{failed_version}.yaml"
            )
            failed_rule.parent.mkdir(parents=True, exist_ok=True)
            failed_rule.write_text(
                yaml.safe_dump(failed_payload, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
            failed_sha = hashlib.sha256(failed_rule.read_bytes()).hexdigest()
            failed_build_id = "build-failed-candidate"
            self.store.create_rule_version(
                RuleVersion(
                    rule_id=definition.rule_id,
                    rule_version=failed_version,
                    sha256=failed_sha,
                    path=failed_rule.relative_to(self.rules).as_posix(),
                    status="candidate",
                    parent_version=original_version,
                    source_build_id=failed_build_id,
                )
            )
            self.store.create_build(
                BuildRecord(
                    build_id=failed_build_id,
                    site_key=definition.site_key,
                    origin_task_id=self.node_id,
                    state="FINISHED",
                    outcome="succeeded",
                    rule_id=definition.rule_id,
                    rule_version=failed_version,
                    target_rule_version=failed_version,
                    target_rule_sha256=failed_sha,
                    feedback_id=feedback_id,
                    feedback_ids=[feedback_id],
                    validation={"status": "FAILED"},
                )
            )
            self.store.update_feedback(
                feedback_id,
                status="TRIAGED",
                triage="RULE_REPAIR",
                repair_build_id=failed_build_id,
            )

            continued = client.post(
                f"/api/builds/{failed_build_id}/repair-candidate",
                json={"request_id": "continue-failed-candidate"},
                headers=CLIENT_HEADERS,
            )
            self.assertEqual(continued.status_code, 202, continued.text)
            continued_id = continued.json()["build"]["build_id"]
            continued_record = self.store.get_build(continued_id)
            assert continued_record is not None
            self.assertEqual(continued_record.feedback_id, feedback_id)
            self.assertIn(feedback_id, continued_record.feedback_ids or [])
            self.assertEqual(
                continued_record.request.get("base_rule_version"), failed_version
            )
            self.assertEqual(
                continued_record.request.get("regression_rule_version"),
                original_version,
            )
            self.assertEqual(
                self.store.get_feedback(feedback_id).status, "REPAIRING"
            )

            result = self._wait_ready(client, continued_id)
            self.assertEqual(result["outcome"], "succeeded", result.get("error"))
            continuation = self.store.get_rule_version(
                definition.rule_id, "2026.11.23-3"
            )
            assert continuation is not None
            self.assertEqual(continuation.parent_version, failed_version)
            self.assertEqual(
                self.store.get_feedback(feedback_id).status,
                "AWAITING_ACTIVATION",
            )
            activated = client.post(
                f"/api/workbench/tasks/{self.node_id}/rule/activate",
                json={
                    "request_id": "activate-continuation",
                    "rule_version": "2026.11.23-3",
                    "expected_current_version": original_version,
                },
                headers=CLIENT_HEADERS,
            )
            self.assertEqual(activated.status_code, 200, activated.text)
            self.assertEqual(
                self.store.get_feedback(feedback_id).status, "AWAITING_RERUN"
            )
            updated = self.store.get_workbench_task_def(self.node_id)
            assert updated is not None
            self.assertEqual(updated.rule_version, "2026.11.23-3")

    def test_running_build_can_be_cancelled_from_api(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        with self._client(manager) as client:
            record = manager.start(self.target)
            self._wait_for_build_state(client, record.build_id, "RUNNING")
            cancelled = client.post(f"/api/builds/{record.build_id}/cancel")
            self.assertEqual(cancelled.status_code, 202, cancelled.text)
            result = self._wait_for_build_state(
                client, record.build_id, "CANCELLED", "FINISHED", timeout=10
            )
            self.assertIn(result["state"], {"CANCELLED", "FINISHED"})
            if result["state"] == "FINISHED":
                self.assertIn("cancel", (result.get("error") or "").lower())


    def test_pausing_build_can_be_cancelled_from_api(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        with self._client(manager) as client:
            record = manager.start(self.target)
            self._wait_for_build_state(client, record.build_id, "RUNNING")
            paused = client.post(f"/api/builds/{record.build_id}/pause")
            self.assertEqual(paused.status_code, 202, paused.text)
            self._wait_for_build_state(
                client, record.build_id, "PAUSING", "PAUSED", timeout=10
            )
            cancelled = client.post(f"/api/builds/{record.build_id}/cancel")
            self.assertEqual(cancelled.status_code, 202, cancelled.text)
            result = self._wait_for_build_state(
                client, record.build_id, "CANCELLED", "FINISHED", timeout=10
            )
            self.assertIn(result["state"], {"CANCELLED", "FINISHED"})
            if result["state"] == "FINISHED":
                self.assertIn("cancel", (result.get("error") or "").lower())

    def test_stop_interrupts_turn_and_keeps_session_for_continue(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        with self._client(manager) as client:
            record = manager.start(self.target)
            self._wait_for_build_state(client, record.build_id, "RUNNING")
            stopped = client.post(f"/api/builds/{record.build_id}/stop")
            self.assertEqual(stopped.status_code, 202, stopped.text)
            payload = stopped.json()["build"]
            self.assertEqual(payload["state"], "FINISHED")
            self.assertEqual(payload["outcome"], "interrupted")
            self.assertEqual(payload["error_class"], "user_stop")
            self.assertTrue(payload["session_id"])
            self.assertTrue(payload["workspace"])
            # The same build can be continued; no new build id is created.
            continued = client.post(
                f"/api/builds/{record.build_id}/continue",
                json={"message": "继续", "request_id": "stop-then-continue"},
            )
            self.assertEqual(continued.status_code, 202, continued.text)
            self.assertEqual(
                continued.json()["build"]["build_id"], record.build_id
            )
            client.post(f"/api/builds/{record.build_id}/cancel")

    def test_stop_rejects_terminal_and_queued_builds(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        with self._client(manager) as client:
            running = manager.start(self.target)
            self._wait_for_build_state(client, running.build_id, "RUNNING")
            queued = manager.start(self._queued_target())
            self._wait_for_build_state(client, queued.build_id, "QUEUED")
            queued_stop = client.post(f"/api/builds/{queued.build_id}/stop")
            self.assertIn(queued_stop.status_code, {404, 409}, queued_stop.text)
            cancel_running = client.post(f"/api/builds/{running.build_id}/cancel")
            self.assertEqual(cancel_running.status_code, 202, cancel_running.text)
            terminal_stop = client.post(f"/api/builds/{running.build_id}/stop")
            self.assertEqual(terminal_stop.status_code, 409, terminal_stop.text)

    def test_bulk_stop_marks_only_live_builds_interrupted(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        with self._client(manager) as client:
            running = manager.start(self.target)
            self._wait_for_build_state(client, running.build_id, "RUNNING")
            queued = manager.start(self._queued_target())
            self._wait_for_build_state(client, queued.build_id, "QUEUED")
            response = client.post(
                "/api/builds/bulk/control",
                json={
                    "action": "stop",
                    "build_ids": [running.build_id, queued.build_id],
                },
            )
            self.assertEqual(response.status_code, 202, response.text)
            payload = response.json()
            self.assertEqual(payload["succeeded"], 1, payload)
            self.assertEqual(payload["skipped"], 1, payload)
            by_id = {item["build_id"]: item for item in payload["items"]}
            self.assertTrue(by_id[running.build_id]["ok"])
            self.assertEqual(by_id[running.build_id]["outcome"], "interrupted")
            self.assertEqual(by_id[queued.build_id]["code"], "INVALID_STATE")
            client.post(f"/api/builds/{queued.build_id}/cancel")

    def test_bulk_control_cancels_running_and_queued_builds(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        with self._client(manager) as client:
            running = manager.start(self.target)
            self._wait_for_build_state(client, running.build_id, "RUNNING")
            queued = manager.start(self._queued_target())
            self._wait_for_build_state(client, queued.build_id, "QUEUED")
            response = client.post(
                "/api/builds/bulk/control",
                json={
                    "action": "cancel",
                    "build_ids": [
                        running.build_id,
                        queued.build_id,
                        running.build_id,
                    ],
                },
            )
            self.assertEqual(response.status_code, 202, response.text)
            payload = response.json()
            self.assertEqual(payload["succeeded"], 2, payload)
            self.assertEqual(payload["skipped"], 0, payload)
            self.assertEqual(payload["failed"], 0, payload)
            self.assertEqual(len(payload["items"]), 2, payload)
            self.assertEqual(
                {item["state"] for item in payload["items"]},
                {"CANCELLED"},
                payload,
            )
            again = client.post(
                "/api/builds/bulk/control",
                json={
                    "action": "cancel",
                    "build_ids": [running.build_id, queued.build_id],
                },
            )
            self.assertEqual(again.status_code, 202, again.text)
            self.assertEqual(again.json()["skipped"], 2, again.json())

    def test_bulk_pause_skips_queued_and_reports_unknown_builds(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        with self._client(manager) as client:
            running = manager.start(self.target)
            self._wait_for_build_state(client, running.build_id, "RUNNING")
            queued = manager.start(self._queued_target())
            self._wait_for_build_state(client, queued.build_id, "QUEUED")
            response = client.post(
                "/api/builds/bulk/control",
                json={
                    "action": "pause",
                    "build_ids": [queued.build_id, "build-missing"],
                },
            )
            self.assertEqual(response.status_code, 202, response.text)
            payload = response.json()
            self.assertEqual(payload["succeeded"], 0, payload)
            self.assertEqual(payload["skipped"], 1, payload)
            self.assertEqual(payload["failed"], 1, payload)
            by_id = {item["build_id"]: item for item in payload["items"]}
            self.assertEqual(by_id[queued.build_id]["code"], "INVALID_STATE")
            self.assertEqual(by_id[queued.build_id]["state"], "QUEUED")
            self.assertEqual(by_id["build-missing"]["code"], "NOT_FOUND")
            client.post(
                "/api/builds/bulk/control",
                json={
                    "action": "cancel",
                    "build_ids": [running.build_id, queued.build_id],
                },
            )

    def test_bulk_pause_and_resume_round_trip(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        with self._client(manager) as client:
            record = manager.start(self.target)
            self._wait_for_build_state(client, record.build_id, "RUNNING")
            paused = client.post(
                "/api/builds/bulk/control",
                json={"action": "pause", "build_ids": [record.build_id]},
            )
            self.assertEqual(paused.status_code, 202, paused.text)
            self.assertEqual(paused.json()["succeeded"], 1, paused.json())
            self._wait_for_build_state(
                client, record.build_id, "PAUSING", "PAUSED", timeout=10
            )
            resumed = client.post(
                "/api/builds/bulk/control",
                json={"action": "resume", "build_ids": [record.build_id]},
            )
            self.assertEqual(resumed.status_code, 202, resumed.text)
            self.assertEqual(resumed.json()["succeeded"], 1, resumed.json())
            self.assertEqual(resumed.json()["items"][0]["state"], "RUNNING")
            client.post(f"/api/builds/{record.build_id}/cancel")

    def test_control_without_a_live_session_reports_not_found(self) -> None:
        # A ledger row can survive without a live harness session (crash,
        # external session cleanup).  Control must report that, not 500.
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        with self._client(manager) as client:
            self.store.create_build(
                BuildRecord(
                    build_id="build-no-session",
                    site_key="example.fr",
                    state="PAUSED",
                    mode="build",
                    created_at="2026-12-08T10:00:00Z",
                    updated_at="2026-12-08T10:00:00Z",
                )
            )
            described = client.get("/api/builds/build-no-session")
            self.assertEqual(described.status_code, 200, described.text)
            resumed = client.post("/api/builds/build-no-session/resume")
            self.assertEqual(resumed.status_code, 404, resumed.text)
            self.assertEqual(resumed.json()["error"]["code"], "NOT_FOUND")
            paused = client.post("/api/builds/build-no-session/pause")
            self.assertEqual(paused.status_code, 404, paused.text)

    def test_paused_build_can_receive_an_interjection(self) -> None:
        adapter = FakeBuildAdapter(self.root, hang=True)
        manager = self._manager(adapter)
        with self._client(manager) as client:
            record = manager.start(self.target)
            self._wait_for_build_state(client, record.build_id, "RUNNING")
            paused = client.post(f"/api/builds/{record.build_id}/pause")
            self.assertEqual(paused.status_code, 202, paused.text)
            self._wait_for_build_state(
                client, record.build_id, "PAUSING", "PAUSED", timeout=10
            )
            response = client.post(
                f"/api/builds/{record.build_id}/interject",
                json={"message": "把价格口径固定为页面公开价"},
            )
            self.assertEqual(response.status_code, 202, response.text)
            self.assertEqual(
                adapter.prompts[-1],
                (record.build_id, "把价格口径固定为页面公开价"),
            )
            self.assertEqual(response.json()["build"]["state"], "RUNNING")

    def test_harness_log_endpoint_requires_a_persisted_file(self) -> None:
        workspace = self.root / "build-log-workspace"
        (workspace / "logs").mkdir(parents=True)
        self.store.create_build(
            BuildRecord(
                build_id="build-log",
                site_key="example.fr",
                state="FINISHED",
                outcome="succeeded",
                workspace=str(workspace),
            )
        )
        manager = self._manager(FakeBuildAdapter(self.root))
        self.addCleanup(manager.shutdown)
        with self._client(manager) as client:
            missing = client.get("/api/builds/build-log/harness-log")
            self.assertEqual(missing.status_code, 404)
            log = workspace / "logs" / "opencode.log"
            log.write_text("started\n", encoding="utf-8")
            response = client.get("/api/builds/build-log/harness-log")
            self.assertEqual(response.status_code, 200)
            self.assertIn("started", response.text)
            described = client.get("/api/builds/build-log").json()["build"]
            self.assertTrue(described["harness_log_available"])


class DuplicateProductSampleTests(unittest.TestCase):
    def test_rejects_identical_names(self) -> None:
        samples = [
            {"name": "Premier Angling", "primary_image_url": f"https://x/{i}.jpg"}
            for i in range(3)
        ]
        error = _duplicate_product_sample_error(samples)
        self.assertIn("share name", error or "")

    def test_rejects_identical_images(self) -> None:
        samples = [
            {"name": f"Product {i}", "primary_image_url": "https://x/avatar.jpg"}
            for i in range(3)
        ]
        error = _duplicate_product_sample_error(samples)
        self.assertIn("share primary image", error or "")

    def test_allows_distinct_or_short_samples(self) -> None:
        self.assertIsNone(
            _duplicate_product_sample_error(
                [{"name": "Same"}, {"name": "Same"}]
            )
        )
        self.assertIsNone(
            _duplicate_product_sample_error(
                [
                    {"name": "A", "primary_image_url": "https://x/a.jpg"},
                    {"name": "B", "primary_image_url": "https://x/b.jpg"},
                    {"name": "C", "primary_image_url": "https://x/c.jpg"},
                ]
            )
        )


if __name__ == "__main__":
    unittest.main()
