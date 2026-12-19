from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ecom_crawler.runtime.resources import pid_alive
from tests.parallel_runner import run_parallel
from tests.run import (
    GROUPS,
    PARALLEL_GROUPS,
    _module_estimates,
    iter_cases,
    load_suite,
    load_test_timings,
    main,
    parallel_plan,
    resolve_jobs,
    run_suite,
    split_full_suite,
)


class TimingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tests = list(iter_cases(load_suite("quick", ["test_normalize."])))

    def test_new_cases_use_selected_median_without_inheriting_module_remainder(self) -> None:
        first, second, third, new, another, removed = self.tests[:6]
        timings = {first.id(): 0.3, second.id(): 0.4, third.id(): 15, removed.id(): 60}
        for added in ([new], [new, another]):
            selected = [first, second, third, *added]
            self.assertEqual(
                _module_estimates(selected, timings), [0.3, 0.4, 15, *([0.4] * len(added))],
            )

    def test_sparse_samples_do_not_multiply_a_single_slow_case(self) -> None:
        first, second, new = self.tests[:3]
        for samples in ([], [25], [25, 0.0]):
            selected = [first, second][:len(samples)] + [new]
            timings = {
                case.id(): value for case, value in zip(selected[:-1], samples, strict=True)
            }
            self.assertEqual(_module_estimates(selected, timings), [*samples, 0.1])

    def test_missing_time_has_a_floor_without_overwriting_measured_zeroes(self) -> None:
        timings = {case.id(): 0.0 for case in self.tests[:3]}
        self.assertEqual(_module_estimates(self.tests[:4], timings), [0, 0, 0, 0.05])

    def test_invalid_timings_are_ignored_and_zero_is_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "times.json"
            path.write_text(
                '{"a": 0, "b": -1, "c": 1e999, "d": true, "e": "bad", "f": 0.4}',
                encoding="utf-8",
            )
            self.assertEqual(load_test_timings(path), {"a": 0, "f": 0.4})

    def test_zero_timings_still_fill_all_workers(self) -> None:
        suite = unittest.TestSuite(self.tests)
        with patch("tests.run.load_test_timings", return_value={t.id(): 0 for t in self.tests}):
            shards = split_full_suite(suite, jobs=4)
        self.assertEqual(len(parallel_plan(shards, full_suite=suite)), 4)


class TestSelectionTests(unittest.TestCase):
    def test_daily_groups_cover_full_discovery(self) -> None:
        discovered = {test.id() for test in iter_cases(load_suite("all", []))}
        grouped = {
            test.id()
            for group in GROUPS
            for test in iter_cases(load_suite(group, []))
        }
        self.assertSetEqual(discovered, grouped)

    def test_empty_filter_result_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "no tests matched"):
            load_suite("quick", ["no_such_test_in_this_project"])

    def test_project_parallel_groups_are_disjoint(self) -> None:
        plan = parallel_plan({group: load_suite(group, []) for group in PARALLEL_GROUPS})
        self.assertEqual(tuple(plan), ("build", "runtime"))

    def test_overlapping_groups_are_rejected(self) -> None:
        test = unittest.FunctionTestCase(lambda: None)
        with self.assertRaisesRegex(ValueError, "overlapping"):
            parallel_plan({name: unittest.TestSuite([test]) for name in PARALLEL_GROUPS})

    def test_empty_group_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "empty"):
            parallel_plan({"build": unittest.TestSuite()})

    def test_full_shards_cover_the_suite_and_keep_browser_modules_together(self) -> None:
        full_suite = unittest.TestSuite([load_suite("browser", []), load_suite("quick", [])])
        shards = split_full_suite(full_suite)
        plan = parallel_plan(shards, full_suite=full_suite)
        self.assertEqual(len(plan), 2)
        modules = [{type(test).__module__ for test in iter_cases(shard)} for shard in shards.values()]
        browser = {f"tests.{name}" for name in GROUPS["browser"]}
        self.assertEqual([names & browser for names in modules if names & browser], [browser])

    def test_full_plan_rejects_an_omitted_shard(self) -> None:
        full_suite = load_suite("quick", [])
        shards = split_full_suite(full_suite)
        shards.pop(next(iter(shards)))
        with self.assertRaisesRegex(ValueError, "differ from selected tests"):
            parallel_plan(shards, full_suite=full_suite)

    def test_full_suite_defaults_by_cpu_and_respects_overrides(self) -> None:
        with patch("tests.run.os.cpu_count", return_value=2):
            self.assertEqual(resolve_jobs("all", None, []), 2)
        with patch("tests.run.os.cpu_count", return_value=4):
            self.assertEqual(resolve_jobs("all", None, []), 2)
        with patch("tests.run.os.cpu_count", return_value=10):
            self.assertEqual(resolve_jobs("all", None, []), 4)
        self.assertEqual(resolve_jobs("all", None, ["BatchApiTests"]), 1)
        self.assertEqual(resolve_jobs("all", 1, []), 1)
        self.assertEqual(resolve_jobs("all", 6, []), 6)
        self.assertEqual(resolve_jobs("quick", None, []), 1)
        self.assertEqual(resolve_jobs("parallel", None, []), 2)

    def test_explicit_jobs_shard_only_the_selected_group_and_patterns(self) -> None:
        patterns = ["test_workbench.", "test_web.", "test_builds."]
        expected = [test.id() for test in iter_cases(load_suite("api", patterns))]
        self.assertTrue(any(name.startswith("tests.test_web.") for name in expected))
        self.assertTrue(any(name.startswith("tests.test_workbench.") for name in expected))
        self.assertFalse(any(name.startswith("tests.test_builds.") for name in expected))
        filters = [arg for pattern in patterns for arg in ("-k", pattern)]
        with (
            patch("sys.path", sys.path.copy()),
            patch("tests.parallel_runner.run_parallel", return_value=0) as run,
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(main(["api", *filters, "-j", "4"]), 0)
        shards = run.call_args.kwargs["tests_by_shard"]
        self.assertEqual(len(shards), 4)
        self.assertCountEqual(
            [name for names in shards.values() for name in names], expected,
        )

    def test_filtered_runs_default_to_serial_and_groups_can_opt_in(self) -> None:
        self.assertEqual(resolve_jobs("api", None, ["test_workbench."]), 1)
        self.assertEqual(resolve_jobs("api", 4, []), 4)
        self.assertEqual(resolve_jobs("all", 2, ["test_web."]), 2)

    def test_invalid_parallel_selections_fail_before_starting_workers(self) -> None:
        for args, reason in (
            (["api", "-j", "2", "-k", "no_such_test"], "no tests matched"),
            (["browser", "-j", "2"], "cannot split"),
            (["parallel", "-j", "2"], "--jobs"),
            (["parallel", "-k", "test_web."], "--match"),
            (["api", "-j", "1", "--record-timings"], "--record-timings"),
            (["all", "-j", "1", "-k", "test_web.", "--record-timings"], "--record-timings"),
        ):
            report = io.StringIO()
            with (
                self.subTest(args=args),
                patch("sys.path", sys.path.copy()),
                patch("tests.parallel_runner.run_parallel") as run,
                contextlib.redirect_stderr(report),
            ):
                with self.assertRaises(SystemExit) as exit_info:
                    main(args)
                self.assertEqual(exit_info.exception.code, 2)
                self.assertIn(reason, report.getvalue())
                run.assert_not_called()

    def test_large_module_is_split_across_four_shards(self) -> None:
        full_suite = load_suite("build", [])
        shards = split_full_suite(full_suite, jobs=4)
        plan = parallel_plan(shards, full_suite=full_suite)
        self.assertEqual(len(plan), 4)
        modules = [
            {type(test).__module__ for test in iter_cases(shard)}
            for shard in shards.values()
        ]
        build_shards = [names for names in modules if "tests.test_builds" in names]
        self.assertGreater(len(build_shards), 1)

    def test_suite_can_be_filtered_by_recorded_test_ids(self) -> None:
        full_suite = load_suite("quick", [])
        selected = list(iter_cases(full_suite))[:2]
        ids = [test.id() for test in selected]
        filtered = load_suite("quick", [], test_ids=ids)
        self.assertEqual([test.id() for test in iter_cases(filtered)], ids)
        with self.assertRaisesRegex(ValueError, "test selection not found"):
            load_suite("quick", [], test_ids=["tests.missing.Test.case"])

    def test_quiet_suite_reports_module_timing_and_still_rejects_skips(self) -> None:
        class Fixture(unittest.TestCase):
            @unittest.skip("required fixture unavailable")
            def test_skip(self) -> None:
                pass

        report = io.StringIO()
        with contextlib.redirect_stderr(report):
            code = run_suite(unittest.TestSuite([Fixture("test_skip")]), "fixture", quiet=True)
        self.assertEqual(code, 1)
        self.assertIn("Backend module timings (fixture):", report.getvalue())
        self.assertIn(f"1 tests  {__name__}", report.getvalue())
        self.assertIn("Not verified:", report.getvalue())


_FAKE_WORKER = """
import os, subprocess, sys, tempfile, time
from pathlib import Path
mode, probe, group, fingerprint, receipt, quiet = sys.argv[1:]
receipt = Path(receipt)
marker = receipt.with_suffix('.pid')
staging = marker.with_suffix('.pid.tmp')
staging.write_text(str(os.getpid()), encoding='ascii')
staging.replace(marker)
if sys.stdin.buffer.read(1) != b'1':
    sys.exit(2)
assert Path(tempfile.gettempdir()) == receipt.parent / group
if mode == 'pass':
    # Neither phase can finish without seeing the other: this fails if the
    # runner starts one group and waits before starting the second.
    (receipt.parent / f'{group}.ready').touch()
    peer = 'runtime' if group == 'build' else 'build'
    while not (receipt.parent / f'{peer}.ready').exists():
        time.sleep(0.02)
if mode == 'residue':
    (Path(tempfile.gettempdir()) / f'{group}-leftover.txt').write_text('x', encoding='ascii')
if group == 'build':
    if mode == 'timeout':
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        Path(probe).write_text(str(child.pid), encoding='ascii')
        time.sleep(30)
    if mode == 'missing-receipt':
        sys.exit(0)
    if mode == 'failed-worker':
        sys.exit(1)
receipt.write_text(fingerprint, encoding='ascii')
"""


class ParallelRunnerTests(unittest.TestCase):
    def _run(self, mode: str, timeout: int = 10) -> tuple[int, str, bool | None]:
        with tempfile.TemporaryDirectory() as temporary:
            probe = Path(temporary) / "child.pid"
            report = io.StringIO()
            with patch("tempfile.tempdir", temporary), contextlib.redirect_stderr(report):
                result = run_parallel(
                    [sys.executable, "-c", _FAKE_WORKER, mode, str(probe)],
                    {"build": "build-expected", "runtime": "runtime-expected"},
                    quiet=True, timeout=timeout,
                )
            alive = pid_alive(int(probe.read_text(encoding="ascii"))) if probe.exists() else None
            if result == 0:
                self.assertEqual(list(Path(temporary).iterdir()), [])
            return result, report.getvalue(), alive

    def test_both_workers_pass_and_remove_their_temporary_directories(self) -> None:
        code, report, _ = self._run("pass")
        self.assertEqual(code, 0, report)
        self.assertRegex(report, r"build: passed in \d+\.\d+s")
        self.assertRegex(report, r"runtime: passed in \d+\.\d+s")

    def test_zero_exit_without_completion_receipt_fails(self) -> None:
        code, report, _ = self._run("missing-receipt")
        self.assertEqual(code, 1, report)
        self.assertIn("build: failed or incomplete", report)

    def test_failed_worker_cannot_be_hidden_by_passing_worker(self) -> None:
        code, report, _ = self._run("failed-worker")
        self.assertEqual(code, 1, report)
        self.assertIn("build: failed or incomplete", report)
        self.assertIn("runtime: passed", report)

    def test_left_temporary_file_is_named_in_the_failure(self) -> None:
        code, report, _ = self._run("residue")
        self.assertEqual(code, 1, report)
        self.assertIn("left a process or temporary files behind", report)
        self.assertIn("build-leftover.txt", report)
        self.assertIn("runtime-leftover.txt", report)

    def test_timeout_reclaims_worker_and_its_child(self) -> None:
        code, report, alive = self._run("timeout", timeout=3)
        self.assertEqual(code, 1, report)
        self.assertIn("parallel time limit reached", report)
        self.assertNotIn("cleanup could not be confirmed", report)
        self.assertIs(alive, False, report)
