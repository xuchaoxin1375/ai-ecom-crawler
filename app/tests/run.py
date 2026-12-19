"""Run selected backend checks without replacing unittest discovery."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import unittest
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

TESTS = Path(__file__).resolve().parent
GROUPS = {
    "quick": (
        "test_schema",
        "test_normalize",
        "test_csv_contract",
        "test_rule_diff",
        "test_logging_setup",
    ),
    "api": (
        "test_web",
        "test_target",
        "test_feedback",
        "test_build_trace_settings",
        "test_image_proxy",
        "test_migrate_rules",
        "test_page_preview",
        "test_preferences",
        "test_preview_settings",
        "test_workbench",
        "test_build_delete",
        "test_run_config",
        "test_system_metrics",
        "test_monitor",
        "test_diagnostics",
        "test_proxy_models",
        "test_proxy_settings",
        "test_proxy_discovery",
        "test_proxy_mihomo",
        "test_proxy_webshare",
        "test_proxy_webshare_config",
        "test_proxy_metacubexd",
        "test_proxy_service",
        "test_proxy_monitor",
        "test_proxy_health",
        "test_subscriptions",
        "test_bridge",
    ),
    "build": (
        "test_builds",
        "test_build_check",
        "test_build_tools",
        "test_dependencies",
        "test_dependency_bridge",
        "test_efficiency",
        "test_harness",
        "test_live_probe",
        "test_visual_evidence",
        "test_preflight",
        "test_rule_diff",
        "test_runtime_env",
        "test_service",
        "test_trace",
    ),
    "runtime": (
        "test_archive",
        "test_atomic",
        "test_cli",
        "test_collection_policy",
        "test_control",
        "test_control_flow",
        "test_execution",
        "test_hybrid",
        "test_identity",
        "test_lease",
        "test_rate_policy",
        "test_resources",
        "test_shopify",
        "test_stealth",
        "test_stop_evidence",
        "test_store_migrations",
        "test_worker_quota",
    ),
    "browser": ("test_browser", "test_browser_actions"),
    "rules": (
        "test_attribute_audit",
        "test_extractors",
        "test_golden_examples",
        "test_option_json_ld",
        "test_pipeline",
        "test_presets",
        "test_rule_preflight",
        "test_transforms",
        "test_url_resolution",
        "test_validate",
    ),
    "manual": ("test_manual_schema", "test_manual_drafts"),
    "telemetry": (
        "test_analysis",
        "test_request_log",
        "test_request_telemetry",
        "test_run_discovery",
        "test_task_analysis_api",
        "test_task_requests_api",
    ),
    "runner": ("test_test_runner",),
}
PARALLEL_GROUPS = ("build", "runtime")
SHARD_PREFIX = "shard-"
PARALLEL_TIMEOUT = 300
_SPLIT_MIN_TESTS = 20
_CHILD = "_parallel-child"
TIMINGS_FILE = TESTS / "test-timings.json"

# Rounded seconds from the Windows serial baseline in docs/23. Modules absent
# from the baseline use an estimate based on their test count. Per-test timings
# in TIMINGS_FILE take precedence when present.
_MODULE_SECONDS = {
    "tests.test_builds": 163,
    "tests.test_workbench": 35,
    "tests.test_web": 31,
    "tests.test_browser_actions": 25,
    "tests.test_hybrid": 10,
    "tests.test_control_flow": 10,
    "tests.test_execution": 8,
    "tests.test_browser": 5,
    "tests.test_test_runner": 5,
    "tests.test_shopify": 3,
    "tests.test_store_migrations": 1,
    "tests.test_stop_evidence": 3,
    "tests.test_run_config": 3,
    "tests.test_feedback": 3,
    "tests.test_resources": 2,
    "tests.test_lease": 2,
    "tests.test_control": 2,
    "tests.test_harness": 2,
    "tests.test_efficiency": 1,
    "tests.test_task_analysis_api": 2,
    "tests.test_image_proxy": 1,
    "tests.test_page_preview": 2,
    "tests.test_rate_policy": 1,
    "tests.test_worker_quota": 1,
    "tests.test_dependency_bridge": 1,
    "tests.test_cli": 1,
    "tests.test_runtime_env": 1,
    "tests.test_service": 1,
    "tests.test_preview_settings": 1,
    "tests.test_build_trace_settings": 1,
    "tests.test_migrate_rules": 1,
}


class ModuleTimingResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.case_times: dict[str, list[float]] = defaultdict(list)
        self.test_times: dict[str, float] = {}
        self._case_started = 0.0

    def startTest(self, test: unittest.TestCase) -> None:
        super().startTest(test)
        self._case_started = time.perf_counter()

    def stopTest(self, test: unittest.TestCase) -> None:
        elapsed = time.perf_counter() - self._case_started
        self.case_times[type(test).__module__].append(elapsed)
        self.test_times[test.id()] = elapsed
        super().stopTest(test)


def load_test_timings(path: Path = TIMINGS_FILE) -> dict[str, float]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    timings: dict[str, float] = {}
    for test_id, value in payload.items():
        if not isinstance(test_id, str):
            continue
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            continue
        if seconds >= 0:
            timings[test_id] = seconds
    return timings


def write_test_timings(path: Path, timings: dict[str, float]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(dict(sorted(timings.items())), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    temporary.replace(path)


def load_suite(
    group: str, patterns: list[str], *, modules: list[str] | None = None,
    test_ids: list[str] | None = None,
) -> unittest.TestSuite:
    loader = unittest.TestLoader()
    loader.testNamePatterns = [
        pattern if any(char in pattern for char in "*?[") else f"*{pattern}*"
        for pattern in patterns
    ] or None
    if modules is not None:
        suite = loader.loadTestsFromNames(modules)
    elif group == "all":
        suite = loader.discover(str(TESTS), top_level_dir=str(TESTS.parent))
    else:
        suite = loader.loadTestsFromNames([f"tests.{name}" for name in GROUPS[group]])
    if loader.errors:
        raise ValueError("Test discovery failed:\n" + "\n".join(loader.errors))
    if test_ids is not None:
        wanted = set(test_ids)
        if len(wanted) != len(test_ids):
            raise ValueError("test selection contains duplicate IDs")
        selected = unittest.TestSuite()
        found: set[str] = set()
        for test in iter_cases(suite):
            if test.id() in wanted:
                selected.addTest(test)
                found.add(test.id())
        missing = sorted(wanted - found)
        if missing:
            raise ValueError("test selection not found: " + ", ".join(missing[:5]))
        suite = selected
    if suite.countTestCases() == 0:
        raise ValueError("no tests matched; check the group and --match pattern")
    return suite


def iter_cases(suite: unittest.TestSuite) -> Iterator[unittest.TestCase]:
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from iter_cases(item)
        else:
            yield item


def _test_ids(suite: unittest.TestSuite) -> Iterator[str]:
    return (test.id() for test in iter_cases(suite))


def _module_estimates(
    module: str, tests: list[unittest.TestCase], timings: dict[str, float],
) -> tuple[dict[str, float], float, int]:
    total = _MODULE_SECONDS.get(module, 0.1 * len(tests))
    known = {test.id(): timings[test.id()] for test in tests if test.id() in timings}
    missing = len(tests) - len(known)
    fallback = max(0.05, (total - sum(known.values())) / missing) if missing else 0.0
    return known, fallback, missing


def _bundle_seconds(
    tests: list[unittest.TestCase], timings: dict[str, float],
) -> float:
    by_module: dict[str, list[unittest.TestCase]] = {}
    for test in tests:
        by_module.setdefault(type(test).__module__, []).append(test)
    total = 0.0
    for module, module_tests in by_module.items():
        known, fallback, missing = _module_estimates(module, module_tests, timings)
        total += sum(known.values()) + fallback * missing
    return total


def split_full_suite(
    suite: unittest.TestSuite, jobs: int = 2,
) -> dict[str, unittest.TestSuite]:
    if jobs < 1:
        raise ValueError("worker count must be positive")
    timings = load_test_timings()
    by_module: dict[str, list[unittest.TestCase]] = {}
    for test in iter_cases(suite):
        by_module.setdefault(type(test).__module__, []).append(test)

    # Keep Chromium integration tests on the same worker to limit contention.
    browser_modules = {f"tests.{name}" for name in GROUPS["browser"]}
    browser_tests: list[unittest.TestCase] = []
    bundles: list[tuple[list[unittest.TestCase], float]] = []
    for module, tests in by_module.items():
        if module in browser_modules:
            browser_tests.extend(tests)
            continue
        known, fallback, _ = _module_estimates(module, tests, timings)
        if len(tests) >= _SPLIT_MIN_TESTS:
            bundles.extend(
                ([test], known.get(test.id(), fallback)) for test in tests
            )
        else:
            bundles.append((tests, _bundle_seconds(tests, timings)))
    if browser_tests:
        bundles.append((browser_tests, _bundle_seconds(browser_tests, timings)))
    if jobs > len(bundles):
        raise ValueError(f"cannot split {len(bundles)} bundles into {jobs} workers")

    shards = {
        f"{SHARD_PREFIX}{index}": unittest.TestSuite()
        for index in range(1, jobs + 1)
    }
    totals = dict.fromkeys(shards, 0.0)
    for tests, weight in sorted(bundles, key=lambda item: (-item[1], item[0][0].id())):
        shard = min(totals, key=lambda name: (totals[name], name))
        for test in tests:
            shards[shard].addTest(test)
        totals[shard] += weight
    return shards


def _fingerprint(ids: list[str]) -> str:
    return hashlib.sha256("\n".join(sorted(ids)).encode("utf-8")).hexdigest()


def default_jobs() -> int:
    """Use at most four workers; leave small machines to two."""
    return min(4, max(2, (os.cpu_count() or 2) // 2))


def resolve_jobs(group: str, jobs: int | None, match: list[str]) -> int:
    """Only unfiltered full discovery and the fixed pair parallelize by default."""
    if group == "parallel":
        return 2
    if jobs is not None:
        return jobs
    return default_jobs() if group == "all" and not match else 1


def parallel_plan(
    suites: dict[str, unittest.TestSuite], *, full_suite: unittest.TestSuite | None = None,
) -> dict[str, str]:
    seen: set[str] = set()
    plan: dict[str, str] = {}
    for name, suite in suites.items():
        ids = list(_test_ids(suite))
        unique = set(ids)
        if not ids or len(unique) != len(ids) or seen & unique:
            raise ValueError(f"empty or overlapping parallel group: {name}")
        seen.update(unique)
        plan[name] = _fingerprint(ids)
    if full_suite is not None and (
        len(seen) != full_suite.countTestCases() or seen != set(_test_ids(full_suite))
    ):
        raise ValueError("parallel shards differ from selected tests")
    return plan


def run_suite(
    suite: unittest.TestSuite, scope: str, *, quiet: bool,
    timings_out: Path | None = None,
) -> int:
    selected = suite.countTestCases()
    sys.stderr.write(f"Backend suite: {scope}; {selected} tests selected\n")
    sys.stderr.flush()
    verbosity = 0 if quiet else 2
    duration_options = {"durations": 10} if sys.version_info >= (3, 12) else {}
    runner = unittest.TextTestRunner(
        verbosity=verbosity, resultclass=ModuleTimingResult, **duration_options,
    )
    result = runner.run(suite)
    timings = [(sum(times), module, len(times)) for module, times in result.case_times.items()]
    sys.stderr.write(f"Backend module timings ({scope}):\n")
    for seconds, module, count in sorted(timings, key=lambda row: (-row[0], row[1])):
        sys.stderr.write(f"  {seconds:8.3f}s  {count:3d} tests  {module}\n")
    for test, reason in result.skipped:
        sys.stderr.write(f"Not verified: {test}: {reason}\n")
    if result.testsRun != selected:
        sys.stderr.write(f"Incomplete run: {result.testsRun} of {selected} selected tests executed\n")
        return 1
    if not result.wasSuccessful() or result.skipped:
        return 1
    if timings_out is not None:
        try:
            write_test_timings(timings_out, result.test_times)
        except OSError as exc:
            sys.stderr.write(f"Could not write test timings: {exc}\n")
            return 1
    return 0


def _run_child(
    scope: str, group: str, expected: str, receipt: str, quiet: str,
) -> int:
    # No test imports or subprocesses before the parent has assigned the job.
    from tests.parallel_runner import wait_for_start_gate

    receipt_path = Path(receipt)
    if not wait_for_start_gate(receipt_path.with_suffix(".pid")):
        return 1
    try:
        test_ids = None
        suite_group = group
        if group.startswith(SHARD_PREFIX):
            test_ids = json.loads(
                receipt_path.with_suffix(".tests").read_text(encoding="utf-8"),
            )
            if not isinstance(test_ids, list) or not all(
                isinstance(test_id, str) for test_id in test_ids
            ):
                raise ValueError(f"invalid test selection in {group}")
            suite_group = scope
        suite = load_suite(suite_group, [], test_ids=test_ids)
        if _fingerprint(list(_test_ids(suite))) != expected:
            raise ValueError(f"test selection changed in {group}")
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    code = run_suite(suite, group, quiet=quiet == "1")
    if code == 0:
        receipt_path.write_text(expected, encoding="ascii")
    return code


def main(argv: list[str] | None = None) -> int:
    """Select a suite, report timings, and fail on empty or incomplete runs."""
    args_list = sys.argv[1:] if argv is None else argv
    sys.path.insert(0, str(TESTS.parent))
    if args_list[:1] == [_CHILD]:
        if len(args_list) != 6:
            return 2
        scope, worker = args_list[1:3]
        if scope == "parallel":
            if worker not in PARALLEL_GROUPS:
                return 2
        elif scope not in (*GROUPS, "all") or not worker.startswith(SHARD_PREFIX):
            return 2
        return _run_child(*args_list[1:])

    parser = argparse.ArgumentParser(
        description="Run backend unittest suites against local fixtures; no live sites or models.",
        allow_abbrev=False,
        epilog=(
            "Examples (with app dev dependencies installed): "
            "python app/tests/run.py; python app/tests/run.py build -k price_regression; "
            "python app/tests/run.py api -k test_workbench. -j 4; "
            "python app/tests/run.py parallel; python app/tests/run.py all; "
            "python app/tests/run.py all --jobs 1. "
            "Browser tests require installed Chromium; "
            "some build tests require Node.js. Tests use temporary files, SQLite, and local "
            "fixture processes as needed. The script does not install dependencies. "
            "Exit codes: 0 all selected tests passed, 1 failed, skipped or timed out, "
            "2 invalid/empty selection or unsupported invocation, 130 interrupted."
        ),
    )
    parser.add_argument(
        "group", nargs="?", default="quick", choices=(*GROUPS, "parallel", "all"),
        help="quick (default): data contracts and logging; named groups: one area; "
        "parallel: build + runtime in two workers, without Chromium; "
        "all: discover the full backend suite (2–4 workers by CPU; --jobs overrides)",
    )
    parser.add_argument(
        "-k", "--match", action="append", default=[], metavar="PATTERN",
        help="filter by test ID substring or glob; repeat to match any given pattern",
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="suppress per-test progress, not the summary",
    )
    parser.add_argument(
        "-j", "--jobs", type=int, choices=tuple(range(1, 9)),
        help="workers for the selected tests (default: 1 for groups and --match, "
        "2–4 by CPU for unfiltered all). The fixed parallel pair does not accept -j",
    )
    parser.add_argument(
        "--timeout", type=int, metavar="SECONDS",
        help=f"wall-clock limit for all parallel workers (default: {PARALLEL_TIMEOUT}s)",
    )
    parser.add_argument(
        "--record-timings", action="store_true",
        help="all --jobs 1 only: update app/tests/test-timings.json after a clean pass",
    )
    args = parser.parse_args(args_list)
    if any(not pattern.strip() for pattern in args.match):
        parser.error("--match requires a non-empty pattern")

    if args.group == "parallel" and (args.jobs is not None or args.match):
        parser.error("the fixed parallel pair does not accept --jobs or --match")
    if args.record_timings and (args.group != "all" or args.jobs != 1 or args.match):
        parser.error("--record-timings requires all --jobs 1 without --match")
    jobs = resolve_jobs(args.group, args.jobs, args.match)
    scope = f"{args.group} (filtered)" if args.match else args.group
    parallel = jobs > 1
    if not parallel and args.timeout is not None:
        parser.error("--timeout is only supported in parallel mode")
    try:
        if parallel:
            if args.timeout is not None and args.timeout < 1:
                parser.error("--timeout must be positive")
            from tests.parallel_runner import run_parallel

            tests_by_shard = None
            if args.group != "parallel":
                selected = load_suite(args.group, args.match)
                shards = split_full_suite(selected, jobs)
                plan = parallel_plan(shards, full_suite=selected)
                sys.stderr.write(f"Sharding {scope}: {selected.countTestCases()} tests selected\n")
                tests_by_shard = {
                    name: tuple(_test_ids(shard)) for name, shard in shards.items()
                }
            else:
                plan = parallel_plan({group: load_suite(group, []) for group in PARALLEL_GROUPS})
            return run_parallel(
                [
                    sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()),
                    _CHILD, args.group,
                ],
                plan, quiet=args.quiet, timeout=args.timeout or PARALLEL_TIMEOUT,
                tests_by_shard=tests_by_shard,
            )
        suite = load_suite(args.group, args.match)
    except ValueError as exc:
        parser.exit(2, f"{exc}\n")
    return run_suite(
        suite, scope, quiet=args.quiet,
        timings_out=TIMINGS_FILE if args.record_timings else None,
    )


if __name__ == "__main__":
    raise SystemExit(main())
