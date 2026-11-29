#!/usr/bin/env python3
"""backup_restore_drill.py - 备份恢复手动演练。

流程：
- 启动本地商品夹具，提交一个小任务并运行到完成；
- 停止服务，用 SQLite Backup API 把账本复制到空目录，同时复制规则和输出；
- 以只读模式在新目录启动服务，下载任务 ZIP；
- 比较恢复前后的商品 CSV、任务结果和规则哈希。

这是手动演练，不进入默认 unittest 发现。证据写入 --root 指定的仓库外目录。

用法：
    python -m uv run --project app --extra dev --frozen --no-sync \
        python app/tests/backup_restore_drill.py --root <evidence-dir>
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import logging
import shutil
import sqlite3
import sys
import time
import zipfile
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))

import recovery_drill as drill

logger = logging.getLogger("backup_restore_drill")

PRODUCT_COUNT = drill.PRODUCT_COUNT


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(
        description="本地账本、规则和输出的备份恢复演练",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例:\n"
            "  python app/tests/backup_restore_drill.py --root C:/evidence/workbench\n"
            "  python app/tests/backup_restore_drill.py --root /tmp/ecom-evidence\n"
        ),
    )
    parser.add_argument(
        "--root",
        type=Path,
        required=True,
        help="证据根目录；脚本会新建 backup-<时间> 子目录",
    )
    parser.add_argument(
        "--keep",
        action="store_true",
        help="保留已存在的同名子目录（默认失败，避免覆盖旧证据）",
    )
    return parser.parse_args(argv)


def sha256(path: Path) -> str:
    """返回文件的 SHA-256。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wait_for_csv(path: Path, timeout: float = 10) -> None:
    """等待任务结果文件落盘。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file() and path.stat().st_size > 0:
            return
        time.sleep(0.1)
    raise RuntimeError(f"result CSV was not written: {path}")


def copy_ledger(source: Path, target: Path) -> None:
    """用 SQLite Backup API 复制账本，避免复制正在写入的 WAL。"""
    with sqlite3.connect(source) as source_db, sqlite3.connect(target) as target_db:
        source_db.backup(target_db)


def export_zip(server: drill.Server, task_id: str) -> bytes:
    """从只读服务下载任务 ZIP。"""
    with urlopen(f"{server.url}/api/tasks/{task_id}/export", timeout=15) as response:
        return response.read()


def run(root: Path, *, keep: bool = False) -> dict:
    """执行一次备份恢复演练并返回报告。"""
    root.mkdir(parents=True, exist_ok=True)
    fixture, origin, gate = drill.start_fixture()
    try:
        rules = root / "rules"
        rules.mkdir(exist_ok=True)
        rule_path = rules / "drill.yaml"
        rule_path.write_text(drill.RULE.replace("__BASE__", origin), encoding="utf-8")
        rule_hash = sha256(rule_path)

        from ecom_crawler.execution import submit_task

        task_id = f"backup-{int(time.time())}"
        submit_task(
            rule_path=rule_path,
            db_path=root / "tasks.db",
            task_id=task_id,
            max_products=PRODUCT_COUNT,
            max_seconds=300,
            max_attempts=2,
        )
        out = root / "out"
        source_server = drill.Server(
            root,
            drill.free_port(),
            root / "tasks.db",
            out,
            rules,
            root / "serve-source.log",
        )
        gate.release.set()
        source_server.start()
        try:
            drill.wait_state(root / "tasks.db", task_id, "FINISHED", 120)
            csv_path = out / task_id / "products.csv"
            wait_for_csv(csv_path)
            source_snapshot = drill.snapshot(root / "tasks.db", task_id)
            source_csv = csv_path.read_bytes()
            source_result = (out / task_id / "task-result.json").read_bytes()
            source_ledger_hash = sha256(root / "tasks.db")
        finally:
            source_server.stop()

        restored = root / "restored"
        if restored.exists():
            if not keep:
                raise FileExistsError(f"restored directory already exists: {restored}")
            shutil.rmtree(restored)
        restored.mkdir()
        copy_ledger(root / "tasks.db", restored / "tasks.db")
        shutil.copytree(rules, restored / "rules")
        shutil.copytree(out, restored / "out")

        read_only = drill.Server(
            root,
            drill.free_port(),
            restored / "tasks.db",
            restored / "out",
            restored / "rules",
            root / "serve-restored.log",
            read_only=True,
        )
        read_only.start()
        try:
            archive_bytes = export_zip(read_only, task_id)
        finally:
            read_only.stop()

        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            names = archive.namelist()
            csv_name = next(name for name in names if name.endswith("products.csv"))
            result_name = next(name for name in names if name.endswith("task-result.json"))
            restored_csv = archive.read(csv_name)
            restored_result = archive.read(result_name)

        restored_ledger_hash = sha256(restored / "tasks.db")
        original_after_hash = sha256(root / "tasks.db")
        restored_rule_hash = sha256(restored / "rules" / rule_path.name)
        checks = {
            "csv_bytes_equal": restored_csv == source_csv,
            "result_bytes_equal": restored_result == source_result,
            "ledger_unchanged": original_after_hash == source_ledger_hash,
            "rule_hash_equal": restored_rule_hash == rule_hash,
            "task_finished": source_snapshot["state"] == "FINISHED",
        }
        failed = [name for name, ok in checks.items() if not ok]
        if failed:
            raise AssertionError(f"backup/restore checks failed: {failed}")

        report = {
            "task_id": task_id,
            "origin": origin,
            "source": {
                "ledger_sha256": source_ledger_hash,
                "rule_sha256": rule_hash,
                "csv_sha256": hashlib.sha256(source_csv).hexdigest(),
                "counts": source_snapshot["counts"],
                "csv_rows": len(list(csv.DictReader(io.StringIO(source_csv.decode("utf-8"))))),
            },
            "restored": {
                "ledger_sha256": restored_ledger_hash,
                "rule_sha256": restored_rule_hash,
                "csv_sha256": hashlib.sha256(restored_csv).hexdigest(),
                "zip_entries": names,
            },
            "checks": checks,
        }
        (root / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return report
    finally:
        gate.release.set()
        fixture.shutdown()


def main() -> int:
    """入口函数：返回进程退出码。"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    args = parse_args()
    root = args.root.resolve() / f"backup-{time.strftime('%Y%m%d-%H%M%S')}"
    try:
        logger.info("开始备份恢复演练: %s", root)
        report = run(root, keep=args.keep)
        logger.info("演练完成: %s", root)
        print(json.dumps({"ok": True, "root": str(root), **report["checks"]}, ensure_ascii=False))
        return 0
    except Exception:
        logger.exception("备份恢复演练失败: %s", root)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
