from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ecom_crawler.runtime.store import (
    SCHEMA_VERSION,
    TaskStore,
    backup_ledger,
)


class StoreMigrationTests(unittest.TestCase):
    def _user_version(self, path: Path) -> int:
        connection = sqlite3.connect(path)
        try:
            return int(connection.execute("PRAGMA user_version").fetchone()[0])
        finally:
            connection.close()

    def test_new_ledger_stamps_schema_version_without_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            db_path = Path(temporary) / "tasks.db"
            TaskStore(db_path)
            self.assertEqual(self._user_version(db_path), SCHEMA_VERSION)
            self.assertEqual(list(Path(temporary).glob("*.pre-migration-*.bak")), [])

    def test_existing_ledger_backs_up_before_migration_and_keeps_data(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            db_path = root / "tasks.db"
            store = TaskStore(db_path)
            store.set_setting("keep-me", "yes")
            connection = sqlite3.connect(db_path)
            try:
                connection.execute("PRAGMA user_version = 0")
                connection.commit()
            finally:
                connection.close()

            migrated = TaskStore(db_path)

            self.assertEqual(migrated.get_setting("keep-me"), "yes")
            self.assertEqual(self._user_version(db_path), SCHEMA_VERSION)
            backups = list(root.glob("tasks.db.pre-migration-*.bak"))
            self.assertEqual(len(backups), 1)
            backup_connection = sqlite3.connect(backups[0])
            try:
                row = backup_connection.execute(
                    "SELECT value FROM app_settings WHERE key = 'keep-me'"
                ).fetchone()
            finally:
                backup_connection.close()
            self.assertEqual(row, ("yes",))

    def test_reopening_migrated_ledger_does_not_create_another_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            db_path = root / "tasks.db"
            TaskStore(db_path)
            connection = sqlite3.connect(db_path)
            try:
                connection.execute("PRAGMA user_version = 0")
                connection.commit()
            finally:
                connection.close()

            TaskStore(db_path).set_setting("after-migration", "ok")
            TaskStore(db_path)

            backups = list(root.glob("tasks.db.pre-migration-*.bak"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(self._user_version(db_path), SCHEMA_VERSION)

    def test_failed_migration_rolls_back_and_keeps_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            db_path = root / "tasks.db"
            TaskStore(db_path)
            connection = sqlite3.connect(db_path)
            try:
                connection.execute("PRAGMA user_version = 0")
                connection.commit()
            finally:
                connection.close()

            def failing_migration(
                _store: TaskStore, connection: sqlite3.Connection
            ) -> None:
                connection.execute(
                    "CREATE TABLE partial_migration_probe (id INTEGER)"
                )
                raise RuntimeError("migration failed")

            with (
                mock.patch.object(
                    TaskStore, "_apply_schema_migrations", failing_migration
                ),
                self.assertRaisesRegex(RuntimeError, "migration failed"),
            ):
                TaskStore(db_path)

            self.assertEqual(self._user_version(db_path), 0)
            check = sqlite3.connect(db_path)
            try:
                probe = check.execute(
                    "SELECT 1 FROM sqlite_master WHERE name = 'partial_migration_probe'"
                ).fetchone()
            finally:
                check.close()
            self.assertIsNone(probe)
            self.assertTrue(list(root.glob("tasks.db.pre-migration-*.bak")))

    def test_newer_schema_version_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            db_path = Path(temporary) / "tasks.db"
            TaskStore(db_path)
            connection = sqlite3.connect(db_path)
            try:
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
                connection.commit()
            finally:
                connection.close()
            with self.assertRaisesRegex(RuntimeError, "newer than"):
                TaskStore(db_path)

    def test_backup_ledger_preserves_uncheckpointed_wal_pages(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "tasks.db"
            destination = root / "backup" / "tasks.db.bak"
            writer = sqlite3.connect(source)
            try:
                writer.execute("PRAGMA journal_mode=WAL")
                writer.execute("CREATE TABLE probe (value TEXT NOT NULL)")
                writer.execute("INSERT INTO probe VALUES ('from-wal')")
                writer.commit()
                self.assertGreater(
                    (root / "tasks.db-wal").stat().st_size,
                    0,
                )
                backup_ledger(source, destination)
            finally:
                writer.close()
            reader = sqlite3.connect(destination)
            try:
                row = reader.execute("SELECT value FROM probe").fetchone()
            finally:
                reader.close()
            self.assertEqual(row, ("from-wal",))


if __name__ == "__main__":
    unittest.main()
