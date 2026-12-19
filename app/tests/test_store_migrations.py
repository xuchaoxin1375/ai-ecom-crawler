from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from ecom_crawler.runtime import store as store_module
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

    def test_setting_snapshot_reads_only_requested_keys_and_refreshes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = TaskStore(Path(temporary) / "tasks.db")
            store.apply_settings({"one": "1", "two": "", "other": "unrelated"})
            with mock.patch.object(store, "_connect", wraps=store._connect) as connect:
                self.assertEqual(
                    store.get_settings("one", "two", "absent"), {"one": "1", "two": ""}
                )
                connect.assert_called_once()
            store.set_setting("one", "changed")
            self.assertEqual(store.get_settings("one"), {"one": "changed"})
            self.assertIsNone(store.get_setting("missing"))

    def test_read_only_settings_support_legacy_ledger_without_settings_table(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "legacy.db"
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE legacy (id INTEGER)")
            store = TaskStore(path, read_only=True)
            self.assertEqual(store.get_settings("one", "two"), {})
            self.assertIsNone(store.get_setting("one"))

    def test_new_ledger_stamps_schema_version_without_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            db_path = Path(temporary) / "tasks.db"
            TaskStore(db_path)
            self.assertEqual(self._user_version(db_path), SCHEMA_VERSION)
            self.assertEqual(list(Path(temporary).glob("*.pre-migration-*.bak")), [])

    def test_broken_schema_rolls_back_new_tables_and_indexes_before_retry(self) -> None:
        broken_schema = """
            CREATE TABLE partial (id INTEGER);
            CREATE INDEX partial_index ON partial(id);
            CREATE TABLE partial (id INTEGER);
        """
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "tasks.db"
            with (
                mock.patch("ecom_crawler.runtime.store.SCHEMA", broken_schema),
                self.assertRaises(sqlite3.OperationalError),
            ):
                TaskStore(path)

            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT name FROM sqlite_master").fetchall(), [])
            self.assertEqual(self._user_version(path), 0)
            TaskStore(path)
            self.assertEqual(self._user_version(path), SCHEMA_VERSION)
            self.assertEqual(list(root.glob("*.pre-migration-*.bak")), [])

    def test_failed_first_migration_rolls_back_the_base_schema(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "tasks.db"
            with (
                mock.patch.object(
                    TaskStore, "_apply_schema_migrations", side_effect=RuntimeError("stop")
                ),
                self.assertRaisesRegex(RuntimeError, "stop"),
            ):
                TaskStore(path)

            with closing(sqlite3.connect(path)) as db:
                self.assertIsNone(db.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone())
            self.assertEqual(self._user_version(path), 0)

    def test_current_ledger_can_reopen_while_another_connection_is_writing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "tasks.db"
            TaskStore(path).set_setting("key", "committed")
            with closing(sqlite3.connect(path)) as writer:
                writer.execute("UPDATE app_settings SET value = 'pending' WHERE key = 'key'")
                self.assertEqual(TaskStore(path).get_setting("key"), "committed")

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
            TaskStore(db_path).set_setting("original", "kept")
            connection = sqlite3.connect(db_path)
            try:
                connection.execute("DROP TABLE manual_drafts")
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

            backups = list(root.glob("tasks.db.pre-migration-*.bak"))
            self.assertEqual(len(backups), 1)
            for path in (db_path, backups[0]):
                with self.subTest(path=path), closing(sqlite3.connect(path)) as db:
                    self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
                    setting = db.execute(
                        "SELECT value FROM app_settings WHERE key = 'original'"
                    ).fetchone()
                    self.assertEqual(setting, ("kept",))
                    extra = db.execute(
                        "SELECT name FROM sqlite_master "
                        "WHERE name IN ('manual_drafts', 'partial_migration_probe')"
                    ).fetchone()
                    self.assertIsNone(extra)

    def test_newer_version_committed_after_backup_is_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "tasks.db"
            TaskStore(path)
            with closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA user_version = 0")
            backup = store_module._backup_sqlite_connection

            def backup_then_upgrade(connection: sqlite3.Connection, destination: Path) -> None:
                backup(connection, destination)
                with closing(sqlite3.connect(path)) as writer:
                    writer.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")

            with (
                mock.patch.object(store_module, "_backup_sqlite_connection", backup_then_upgrade),
                self.assertRaisesRegex(RuntimeError, "newer than"),
            ):
                TaskStore(path)
            self.assertEqual(self._user_version(path), SCHEMA_VERSION + 1)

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
