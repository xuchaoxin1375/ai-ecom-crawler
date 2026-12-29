"""Parallel task worker with cross-process task leases."""

from __future__ import annotations

import hashlib
import logging
import os
import socket
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from scrapling.fetchers import FetcherSession

from ..executor.preflight import format_preflight_errors, preflight_rule
from ..manual.trials import manual_rule_schema_version
from .archive import ArchiveFetcher, ArchiveStore, normalize_archive_mode
from .atomic import write_json
from .browser import BrowserConfig, BrowserFetcher
from .fetcher import DomainLimiter, HybridFetcher, ScraplingFetcher, normalize_engine
from .manual_runner import (
    ManualFetchRule,
    ManualRuleError,
    ManualTaskRunner,
    publish_stopped_manual_task,
    validate_manual_task_rule,
)
from .models import Lease, Task, utc_now
from .resources import cleanup_orphan_profiles, cleanup_task_resources
from .rule import RuleError, RulePackage, load_rule
from .runner import (
    TaskRunner,
    committed_products,
    recovery_takeover,
    task_counts,
    write_product_log,
    write_task_csvs,
)
from .stealth import StealthConfig, StealthFetcher
from .store import LeaseLostError, TaskStore
from .target import run_target_values, target_entry_mode
from .telemetry import RequestRecorder

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FetcherContext:
    """Everything an engine needs to fetch for one leased task."""

    rule: RulePackage
    limiter: DomainLimiter
    store: TaskStore
    task: Task
    lease: Lease
    out_root: Path
    proxy: str | None = None


FetcherFactory = Callable[[FetcherContext], Any]


def engine_plan(rule: RulePackage) -> tuple[str, dict[str, str]]:
    """Return the default engine and per-item-type overrides."""
    fetch = rule.fetch
    default = normalize_engine(str(fetch.get("default_engine", "static")))
    overrides: dict[str, str] = {}
    per_type = fetch.get("per_url_type", {})
    if isinstance(per_type, dict):
        for item_type, value in per_type.items():
            if isinstance(value, dict) and value.get("engine"):
                overrides[str(item_type)] = normalize_engine(str(value["engine"]))
    if rule.product_source:
        # Browser listing waits expect HTML, while the product source needs raw JSON.
        navigation = overrides.get("navigation", default)
        overrides["shopify_json"] = "static" if navigation == "browser" else navigation
    return default, overrides


def _retry_values(rule: RulePackage) -> tuple[int, int]:
    retry = rule.fetch.get("retry", {})
    return (
        max(1, int(retry.get("max_attempts", 2))),
        max(0, int(retry.get("backoff_ms", 1000))),
    )


def _policy_values(context: FetcherContext) -> dict[str, object]:
    policy = context.task.input.get("rate_policy")
    return dict(policy) if isinstance(policy, dict) else {}


def _retry_override(
    context: FetcherContext, max_attempts: int, backoff_ms: int
) -> tuple[int, int]:
    policy = _policy_values(context)
    if policy.get("max_attempts") is not None:
        max_attempts = max(1, int(policy["max_attempts"]))
    if policy.get("backoff_ms") is not None:
        backoff_ms = max(0, int(policy["backoff_ms"]))
    return max_attempts, backoff_ms


def _browser_headless_override(
    context: FetcherContext, *, engine: str
) -> bool | None:
    """Return the run-level headless override, or None to follow the rule."""
    value = (context.task.input or {}).get("browser_assist")
    if not isinstance(value, bool):
        return None
    if value:
        # The task permission opens a window for the challenge engine.  The
        # plain browser engine keeps its rule default unless the rule asks for
        # a visible browser.
        return False if engine == "stealth" else None
    return True


def _make_static(
    context: FetcherContext, recorder: RequestRecorder | None = None
) -> ScraplingFetcher:
    fetch = context.rule.fetch
    manager = FetcherSession(
        impersonate="chrome",
        timeout=float(fetch.get("timeout_ms", 45000)) / 1000,
        retries=1,
        proxy=context.proxy,
    )
    session = manager.__enter__()
    max_attempts, backoff_ms = _retry_values(context.rule)
    max_attempts, backoff_ms = _retry_override(
        context, max_attempts, backoff_ms
    )
    policy = _policy_values(context)
    if policy.get("delay_ms") is not None:
        delay_ms = int(policy["delay_ms"])
    else:
        delay_ms = int(context.task.limits.get("fetch_delay_ms") or 0)
    return ScraplingFetcher(
        session,
        limiter=context.limiter,
        timeout_ms=int(fetch.get("timeout_ms", 45000)),
        max_attempts=max_attempts,
        backoff_ms=backoff_ms,
        delay_ms=delay_ms,
        session_manager=manager,
        recorder=recorder,
        proxy=context.proxy,
    )


def _make_browser(
    context: FetcherContext, recorder: RequestRecorder | None = None
) -> BrowserFetcher:
    max_attempts, backoff_ms = _retry_values(context.rule)
    max_attempts, backoff_ms = _retry_override(
        context, max_attempts, backoff_ms
    )
    config = BrowserConfig.from_fetch(context.rule.fetch)
    if context.proxy and not config.launch.proxy:
        config = replace(
            config,
            launch=replace(config.launch, proxy=context.proxy),
        )
    headless = _browser_headless_override(context, engine="browser")
    if headless is not None:
        config = replace(
            config,
            launch=replace(config.launch, headless=headless),
        )
    return BrowserFetcher(
        context.store,
        task_id=context.task.task_id,
        out_root=context.out_root,
        config=config,
        limiter=context.limiter,
        lease_token=context.lease.token,
        max_attempts=max_attempts,
        backoff_ms=backoff_ms,
        recorder=recorder,
    )


def _make_stealth(
    context: FetcherContext, recorder: RequestRecorder | None = None
) -> StealthFetcher:
    max_attempts, backoff_ms = _retry_values(context.rule)
    max_attempts, backoff_ms = _retry_override(
        context, max_attempts, backoff_ms
    )
    config = StealthConfig.from_fetch(context.rule.fetch)
    if context.proxy and not config.proxy:
        config = replace(config, proxy=context.proxy)
    headless = _browser_headless_override(context, engine="stealth")
    if headless is not None:
        config = replace(config, headless=headless)
    return StealthFetcher(
        context.store,
        task_id=context.task.task_id,
        out_root=context.out_root,
        config=config,
        limiter=context.limiter,
        lease_token=context.lease.token,
        max_attempts=max_attempts,
        backoff_ms=backoff_ms,
        recorder=recorder,
    )


@contextmanager
def default_fetcher(context: FetcherContext) -> Iterator[Any]:
    default, overrides = engine_plan(context.rule)
    engines = {default, *overrides.values()}
    recorder = RequestRecorder(
        Path(context.out_root) / context.task.task_id / "requests.ndjson"
    )
    try:
        if engines == {"static"}:
            fetcher = _make_static(context, recorder)
            try:
                yield fetcher
            finally:
                fetcher.close()
            return
        if engines == {"browser"}:
            fetcher = _make_browser(context, recorder)
            try:
                yield fetcher
            finally:
                fetcher.close()
            return
        if engines == {"stealth"}:
            fetcher = _make_stealth(context, recorder)
            try:
                yield fetcher
            finally:
                fetcher.close()
            return
        builders: dict[str, Callable[[], Any]] = {
            "static": lambda: _make_static(context, recorder),
            "browser": lambda: _make_browser(context, recorder),
            "stealth": lambda: _make_stealth(context, recorder),
        }
        hybrid = HybridFetcher(
            default_engine=default,
            overrides=overrides,
            builders=builders,
        )
        try:
            yield hybrid
        finally:
            hybrid.close()
    finally:
        recorder.close()


class Worker:
    def __init__(
        self,
        store: TaskStore,
        *,
        out_root: str | Path,
        max_tasks: int = 2,
        max_browser_tasks: int = 1,
        per_domain_rps: float = 1.0,
        fetcher_factory: FetcherFactory = default_fetcher,
        lease_ttl_seconds: float = 30.0,
        heartbeat_interval: float | None = None,
        profile_sweep_age_seconds: float = 24 * 60 * 60,
        owner: str | None = None,
        proxy: str | None = None,
    ) -> None:
        self.store = store
        self.out_root = Path(out_root)
        self.proxy = proxy or os.environ.get("ECOM_FETCH_PROXY") or None
        self.max_tasks = max(1, max_tasks)
        self.max_browser_tasks = max(0, max_browser_tasks)
        self._browser_semaphore = (
            threading.BoundedSemaphore(self.max_browser_tasks)
            if self.max_browser_tasks > 0
            else None
        )
        self.limiter = DomainLimiter(per_domain_rps)
        self.fetcher_factory = fetcher_factory
        self.lease_ttl_seconds = max(float(lease_ttl_seconds), 0.5)
        if heartbeat_interval is None:
            heartbeat_interval = min(5.0, self.lease_ttl_seconds / 3)
        self.heartbeat_interval = max(
            0.1, min(float(heartbeat_interval), self.lease_ttl_seconds / 2)
        )
        self.owner = owner or (
            f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
        )
        self._leases: dict[str, Lease] = {}
        self._lease_lock = threading.Lock()
        self._browser_slots: dict[str, str] = {}
        self._browser_slot_lock = threading.Lock()
        self.browser_slot_ttl_seconds = max(30.0, self.lease_ttl_seconds * 2)
        self.profile_sweep_age_seconds = max(
            0.0, float(profile_sweep_age_seconds)
        )
        self._heartbeat_stop = threading.Event()
        self._heartbeat_thread: threading.Thread | None = None
        self._next_settle = 0.0

    @property
    def active_leases(self) -> dict[str, Lease]:
        with self._lease_lock:
            return dict(self._leases)

    def run_once(self, poll_interval: float = 0.2) -> int:
        """Process queued tasks and return when the queue is empty."""
        self._start_heartbeat()
        try:
            return self._run_loop(poll_interval, exit_when_idle=True)
        finally:
            self._stop_heartbeat()

    def run_forever(
        self,
        *,
        stop_event: threading.Event | None = None,
        poll_interval: float = 0.5,
    ) -> int:
        """Keep processing queued tasks until ``stop_event`` is set.

        A stopped worker stops claiming new tasks and joins the tasks already
        running.  Use the cancel command for a task that should end early.
        """
        self._start_heartbeat()
        try:
            return self._run_loop(
                poll_interval,
                exit_when_idle=False,
                stop_event=stop_event,
            )
        finally:
            self._stop_heartbeat()

    def _start_heartbeat(self) -> None:
        if self._heartbeat_thread is not None and self._heartbeat_thread.is_alive():
            return
        self._heartbeat_stop.clear()
        self._heartbeat_thread = threading.Thread(
            target=self._heartbeat_loop,
            name="lease-heartbeat",
            daemon=True,
        )
        self._heartbeat_thread.start()

    def _stop_heartbeat(self) -> None:
        self._heartbeat_stop.set()
        thread = self._heartbeat_thread
        if thread is not None:
            thread.join(timeout=max(1.0, self.heartbeat_interval + 1.0))
        self._heartbeat_thread = None

    def _heartbeat_loop(self) -> None:
        while not self._heartbeat_stop.wait(self.heartbeat_interval):
            leases = self.active_leases
            for lease in leases.values():
                try:
                    renewed = self.store.renew_lease(
                        lease, self.lease_ttl_seconds
                    )
                except Exception:
                    logger.exception(
                        "lease renewal failed for task %s", lease.task_id
                    )
                    renewed = False
                if renewed:
                    continue
                task = self.store.get_task(lease.task_id)
                with self._lease_lock:
                    self._leases.pop(lease.task_id, None)
                if task is not None and task.state in {
                    "FINISHED",
                    "CANCELLED",
                    "PAUSED",
                }:
                    continue
                logger.warning("lease lost for task %s", lease.task_id)
            with self._browser_slot_lock:
                browser_slots = list(self._browser_slots.items())
            for task_id, resource_id in browser_slots:
                if not self.store.renew_browser_slot(
                    task_id,
                    resource_id,
                    ttl_seconds=self.browser_slot_ttl_seconds,
                ):
                    logger.warning(
                        "browser slot lost for task %s (%s)", task_id, resource_id
                    )

    def _register_lease(self, lease: Lease) -> None:
        with self._lease_lock:
            self._leases[lease.task_id] = lease

    def _forget_lease(self, task_id: str) -> None:
        with self._lease_lock:
            self._leases.pop(task_id, None)

    def _release_lease(self, lease: Lease) -> None:
        self._forget_lease(lease.task_id)
        try:
            self.store.release_lease(lease)
        except Exception:
            logger.exception("could not release lease for %s", lease.task_id)

    def _maybe_settle(self, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now < self._next_settle:
            return
        self._next_settle = now + max(0.5, self.lease_ttl_seconds / 2)
        report = self.store.settle_expired_tasks()
        if report["recovered"]:
            logger.warning("settled expired tasks: %s", report)
        tokens = report.get("task_tokens", {})
        for task_id in report.get("task_ids", []):
            self._forget_lease(task_id)
            try:
                cleanup_task_resources(
                    self.store,
                    task_id,
                    lease_token=tokens.get(task_id),
                )
            except Exception:
                logger.exception("resource cleanup failed for task %s", task_id)
        for task in self.store.cancelled_tasks_pending_export():
            try:
                self._publish_stopped_task(task, "USER_CANCELLED", "取消后从账本恢复结果")
            except Exception:
                logger.exception("export recovery failed for task %s", task.task_id)

    def _run_loop(
        self,
        poll_interval: float,
        *,
        exit_when_idle: bool,
        stop_event: threading.Event | None = None,
    ) -> int:
        self.out_root.mkdir(parents=True, exist_ok=True)
        for profile_dir in ("adapter-browser-profile", "stealth-profile"):
            try:
                sweep = cleanup_orphan_profiles(
                    self.store,
                    self.out_root,
                    dirname=profile_dir,
                    min_age_seconds=self.profile_sweep_age_seconds,
                )
                if sweep["removed"] or sweep["failed"]:
                    logger.warning("orphan %s sweep: %s", profile_dir, sweep)
            except Exception:
                logger.exception("orphan %s sweep failed", profile_dir)
        running: dict[str, threading.Thread] = {}
        started = 0
        self._maybe_settle(force=True)
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            self._maybe_settle()
            for task_id, thread in list(running.items()):
                if not thread.is_alive():
                    thread.join()
                    running.pop(task_id, None)
            capacity = self.max_tasks - len(running)
            if capacity > 0:
                for task, lease in self.store.claim_tasks(
                    self.owner,
                    capacity,
                    self.lease_ttl_seconds,
                ):
                    self._register_lease(lease)
                    thread = threading.Thread(
                        target=self._run_task,
                        args=(task, lease),
                        name=f"task-{task.task_id}",
                        daemon=False,
                    )
                    running[task.task_id] = thread
                    thread.start()
                    started += 1

            if exit_when_idle and not running:
                self._maybe_settle(force=True)
                if not self.store.list_tasks({"QUEUED"}):
                    return started
            if stop_event is not None and stop_event.is_set():
                break
            time.sleep(poll_interval)

        for thread in running.values():
            thread.join()
        return started

    @staticmethod
    def _needs_browser(rule: RulePackage) -> bool:
        if rule.kind == "hybrid":
            return True
        default, overrides = engine_plan(rule)
        return bool({"browser", "stealth"} & {default, *overrides.values()})

    def _acquire_browser_slot(self, task_id: str, lease: Lease) -> str | None:
        if self.max_browser_tasks <= 0:
            return None
        while True:
            if not self._ready_to_run(task_id, lease):
                return None
            resource_id = self.store.claim_browser_slot(
                task_id=task_id,
                lease_token=lease.token,
                limit=self.max_browser_tasks,
                ttl_seconds=self.browser_slot_ttl_seconds,
            )
            if resource_id is not None:
                with self._browser_slot_lock:
                    self._browser_slots[task_id] = resource_id
                return resource_id
            time.sleep(0.2)

    def _ready_to_run(self, task_id: str, lease: Lease) -> bool:
        self.store.assert_lease(lease)
        current = self.store.get_task(task_id)
        return current is not None and current.state == "RUNNING"

    def _release_browser_slot(self, task_id: str) -> None:
        with self._browser_slot_lock:
            resource_id = self._browser_slots.pop(task_id, None)
        if resource_id is not None:
            self.store.release_browser_slot(task_id, resource_id)

    def _run_task(self, task: Task, lease: Lease) -> None:
        browser_slot = False
        try:
            if not self._ready_to_run(task.task_id, lease):
                self._fail(task, lease, "ENVIRONMENT_ERROR", "execution stopped before startup")
                return
            rule_path = task.input.get("rule_path")
            if not rule_path:
                self._fail(task, lease, "PLAN_ERROR", "task input has no rule_path")
                return
            try:
                raw_rule = Path(rule_path).read_bytes()
            except OSError as exc:
                self._fail(
                    task,
                    lease,
                    "PLAN_ERROR",
                    f"rule file is unreadable: {type(exc).__name__}: {exc}",
                )
                return
            if (
                task.task_type == "manual"
                or manual_rule_schema_version(raw_rule) == "manual-v1"
            ):
                if task.task_type != "manual":
                    self._fail(
                        task,
                        lease,
                        "PLAN_ERROR",
                        "manual-v1 rule requires task_type=manual",
                    )
                    return
                if manual_rule_schema_version(raw_rule) != "manual-v1":
                    self._fail(
                        task,
                        lease,
                        "PLAN_ERROR",
                        "manual task requires a manual-v1 rule file",
                    )
                    return
                try:
                    plan, snapshot = validate_manual_task_rule(
                        task, rule_path, raw_rule
                    )
                except (ManualRuleError, OSError) as exc:
                    self._fail(task, lease, "PLAN_ERROR", str(exc))
                    return
                fetch_rule = ManualFetchRule.from_task(plan, task)
                if self._browser_semaphore is not None and self._needs_browser(
                    fetch_rule
                ):
                    while not self._browser_semaphore.acquire(timeout=0.2):
                        if not self._ready_to_run(task.task_id, lease):
                            self._fail(
                                task,
                                lease,
                                "ENVIRONMENT_ERROR",
                                "execution stopped while waiting for a browser",
                            )
                            return
                    browser_slot = True
                    self._acquire_browser_slot(task.task_id, lease)
                if not self._ready_to_run(task.task_id, lease):
                    self._fail(
                        task,
                        lease,
                        "ENVIRONMENT_ERROR",
                        "execution stopped before startup",
                    )
                    return
                if "rate_policy" in task.input and task.domain_key:
                    policy = task.input.get("rate_policy")
                    policy = policy if isinstance(policy, dict) else {}
                    self.limiter.configure(
                        task.domain_key,
                        policy.get("per_domain_rps"),
                    )
                task_proxy = task.input.get("proxy")
                context = FetcherContext(
                    rule=fetch_rule,
                    limiter=self.limiter,
                    store=self.store,
                    task=task,
                    lease=lease,
                    out_root=self.out_root,
                    proxy=str(task_proxy) if task_proxy else self.proxy,
                )
                with self.fetcher_factory(context) as fetcher:
                    runner = ManualTaskRunner(
                        self.store,
                        plan,
                        task,
                        snapshot=snapshot,
                        fetcher=fetcher,
                        out_root=self.out_root,
                        lease=lease,
                    )
                    runner.run()
                return
            try:
                rule = load_rule(rule_path)
                rule.validate_task_type(task.task_type)
                if target_entry_mode(rule, task.input.get("target_entry")) is None:
                    raise RuleError("rule no longer covers the requested entry")
                report = preflight_rule(rule_path, rule=rule)
                if not report["ok"]:
                    raise RuleError(
                        "rule preflight failed: "
                        f"{format_preflight_errors(report)}"
                    )
            except Exception as exc:  # noqa: BLE001 - task boundary
                self._fail(task, lease, "PLAN_ERROR", f"{type(exc).__name__}: {exc}")
                return
            if rule.rule_id != task.plan_id or rule.rule_version != task.plan_version:
                self._fail(
                    task,
                    lease,
                    "PLAN_ERROR",
                    "plan version mismatch: "
                    f"task={task.plan_id}@{task.plan_version} "
                    f"rule={rule.rule_id}@{rule.rule_version}",
                )
                return
            if task.rule_sha256:
                actual_sha256 = hashlib.sha256(
                    Path(rule_path).read_bytes()
                ).hexdigest()
                if actual_sha256 != task.rule_sha256:
                    self._fail(
                        task,
                        lease,
                        "PLAN_ERROR",
                        "rule file hash mismatch: "
                        f"task={task.rule_sha256[:12]} file={actual_sha256[:12]}",
                    )
                    return
            if task.rule_package_sha256:
                try:
                    actual_package_sha256 = rule.package_sha256
                except OSError as exc:
                    self._fail(
                        task,
                        lease,
                        "PLAN_ERROR",
                        f"rule package is unreadable: {type(exc).__name__}: {exc}",
                    )
                    return
                if actual_package_sha256 != task.rule_package_sha256:
                    self._fail(
                        task,
                        lease,
                        "PLAN_ERROR",
                        "rule package hash mismatch: "
                        f"task={task.rule_package_sha256[:12]} "
                        f"package={actual_package_sha256[:12]}",
                    )
                    return
            rule_market = str(rule.site.get("market") or "").strip().upper()
            task_market = str(task.market or "").strip().upper()
            if rule_market and task_market and rule_market != task_market:
                self._fail(
                    task,
                    lease,
                    "PLAN_ERROR",
                    "market mismatch: "
                    f"task={task_market} rule={rule_market}",
                )
                return
            if self._browser_semaphore is not None and self._needs_browser(rule):
                while not self._browser_semaphore.acquire(timeout=0.2):
                    if not self._ready_to_run(task.task_id, lease):
                        self._fail(task, lease, "ENVIRONMENT_ERROR", "execution stopped while waiting for a browser")
                        return
                browser_slot = True
                self._acquire_browser_slot(task.task_id, lease)
            if not self._ready_to_run(task.task_id, lease):
                self._fail(task, lease, "ENVIRONMENT_ERROR", "execution stopped before startup")
                return
            try:
                if "rate_policy" in task.input and task.domain_key:
                    policy = task.input.get("rate_policy")
                    policy = policy if isinstance(policy, dict) else {}
                    self.limiter.configure(
                        task.domain_key,
                        policy.get("per_domain_rps"),
                    )
                task_proxy = task.input.get("proxy")
                context = FetcherContext(
                    rule=rule,
                    limiter=self.limiter,
                    store=self.store,
                    task=task,
                    lease=lease,
                    out_root=self.out_root,
                    proxy=str(task_proxy) if task_proxy else self.proxy,
                )
                with self.fetcher_factory(context) as fetcher:
                    archive_config = task.input.get("archive")
                    if isinstance(archive_config, dict):
                        archive_mode = normalize_archive_mode(
                            archive_config.get("mode")
                        )
                        archive_root = (
                            Path(str(archive_config.get("root")))
                            if archive_config.get("root")
                            else self.out_root / "archive"
                        )
                        store = ArchiveStore(
                            archive_root,
                            mode=archive_mode,
                            sample_limit=int(
                                archive_config.get("sample_limit", 20)
                            ),
                            max_bytes=(
                                int(archive_config["max_bytes"])
                                if archive_config.get("max_bytes") is not None
                                else None
                            ),
                            task_id=task.task_id,
                        )
                        fetcher = ArchiveFetcher(
                            fetcher,
                            store,
                            offline=bool(archive_config.get("offline")),
                            reuse=bool(archive_config.get("reuse")),
                        )
                    runner = TaskRunner(
                        self.store,
                        rule,
                        task,
                        fetcher=fetcher,
                        out_root=self.out_root,
                        lease=lease,
                    )
                    runner.run()
            except LeaseLostError:
                logger.warning(
                    "task %s lost its lease; abandoning stale writes",
                    task.task_id,
                )
            except Exception as exc:  # noqa: BLE001 - task boundary
                self._fail(task, lease, "ENVIRONMENT_ERROR", f"{type(exc).__name__}: {exc}")
        except LeaseLostError:
            logger.warning("task %s lost its lease during startup", task.task_id)
        finally:
            if browser_slot:
                self._release_browser_slot(task.task_id)
                if self._browser_semaphore is not None:
                    self._browser_semaphore.release()
            self._release_lease(lease)
            try:
                cleanup_task_resources(
                    self.store,
                    task.task_id,
                    lease_token=lease.token,
                )
            except Exception:
                logger.exception(
                    "resource cleanup failed for task %s", task.task_id
                )

    def _fail(
        self,
        task: Task,
        lease: Lease,
        reason: str,
        detail: str,
    ) -> None:
        try:
            while (current := self.store.get_task(task.task_id)) is not None:
                if current.state not in {"RUNNING", "PAUSING", "CANCELLING"}:
                    return
                max_attempts = int(current.limits.get("max_attempts", 2))
                self.store.reconcile_task(
                    task.task_id, max_attempts, lease=lease, cancel=current.state == "CANCELLING",
                )
                if current.state == "PAUSING":
                    updated = self.store.update_task(
                        task.task_id, lease=lease, expected_state="PAUSING", state="PAUSED",
                    )
                elif current.state == "CANCELLING":
                    updated = self._publish_stopped_task(current, "USER_CANCELLED", "用户取消", lease=lease)
                else:
                    updated = self._publish_stopped_task(current, reason, detail, lease=lease)
                if updated:
                    return
        except LeaseLostError:
            logger.warning("task %s lost its lease; skipping settlement", task.task_id)

    def _publish_stopped_task(
        self, task: Task, reason: str, detail: str, *, lease: Lease | None = None,
    ) -> bool:
        if task.task_type == "manual":
            return publish_stopped_manual_task(
                self.store,
                task,
                out_root=self.out_root,
                reason=reason,
                detail=detail,
                lease=lease,
            )
        cancelled = reason == "USER_CANCELLED"
        state = "CANCELLED" if cancelled else "FINISHED"
        finished_at = task.finished_at or utc_now()
        task_dir = self.out_root / task.task_id
        items = self.store.items(task.task_id)
        products: list[dict[str, Any]] = []
        missing = 0
        product_log = task_dir / "products.jsonl"
        if task.task_type == "product":
            products, _, _, missing, _ = committed_products(product_log, items)
        counts = task_counts(task, items, products)
        outcome = "CANCELLED" if cancelled else "PARTIAL" if (products or counts.get("valid_urls")) else "FAILED"
        if missing:
            detail += f"。缺少 {missing} 条已接纳商品明细"
        rule_site: dict[str, Any] | None = None
        if (
            (not task.market or not task.input.get("locale"))
            and task.rule_path
        ):
            try:
                rule_site = load_rule(Path(task.rule_path)).site
            except (OSError, RuleError):
                rule_site = None
        market, locale = run_target_values(task, rule_site)
        payload = {
            "task_id": task.task_id,
            "task_type": task.task_type,
            "plan_id": task.plan_id,
            "plan_version": task.plan_version,
            "market": market,
            "locale": locale,
            "state": state,
            "outcome": outcome,
            "stop_reason": reason,
            "stop_detail": detail,
            "started_at": task.started_at or task.created_at,
            "finished_at": finished_at,
            "coverage": {"status": "UNKNOWN"},
            "business_acceptance": {"status": "NOT_REVIEWED"},
            "quality_exceptions": [],
            "recovery": {
                "missing_product_records": missing,
                "takeover": recovery_takeover(task),
            },
            "counts": counts,
        }

        def publish() -> None:
            task_dir.mkdir(parents=True, exist_ok=True)
            if products:
                write_product_log(product_log, products)
            write_task_csvs(task_dir, items, products)
            write_json(task_dir / "task-result.json", payload)

        output = dict(task.output)
        output.pop("recovery_export_pending", None)
        return self.store.update_task(
            task.task_id, lease=lease, expected_state=task.state, publish=publish,
            state=state, outcome=outcome, stop_reason=reason, finished_at=finished_at,
            counters={**task.counters, **counts}, output=output,
        )
