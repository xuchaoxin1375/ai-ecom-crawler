"""Per-test SQLite ledgers for API and build scenarios."""

import tempfile
import unittest
from functools import cache
from pathlib import Path

from ecom_crawler.runtime.store import TaskStore, backup_ledger


@cache
def _empty_ledger_bytes() -> bytes:
    # Only immutable SQLite backup bytes outlive the template directory.
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        store = TaskStore(root / "empty.db")
        return backup_ledger(store.path, root / "snapshot.db").read_bytes()


def prepare_empty_ledger(path: Path) -> None:
    if not path.exists():
        path.write_bytes(_empty_ledger_bytes())


def keep_test_wal_open(case: unittest.TestCase, store: TaskStore) -> None:
    # Register after directory cleanup, before any worker cleanup (LIFO).
    # No transaction or application query uses this connection.
    idle = case.enterContext(store._connect())
    case.assertEqual(idle.execute("PRAGMA journal_mode").fetchone()[0], "wal")
