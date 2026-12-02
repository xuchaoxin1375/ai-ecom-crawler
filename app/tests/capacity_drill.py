"""capacity_drill.py - 本地单槽／双槽容量手动演练。

使用两个本地夹具域、三个目标（同域两个、异域一个），分别以 1 槽和 2 槽运行
同一轮任务；记录整体耗时、同域请求间隔、同时运行任务峰值、导出内容和取消隔离。

这是手动演练，不进入默认 unittest 发现。证据写入 --root 指定的仓库外目录。

用法：
    python -m uv run --project app --extra dev --frozen --no-sync \
        python app/tests/capacity_drill.py --root <evidence-dir>
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import logging
import sys
import time
import tracemalloc
import zipfile
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import yaml
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ecom_crawler.runtime.fetcher import DomainLimiter
from ecom_crawler.runtime.models import (
    RuleVersion,
    SiteRule,
    WorkbenchNode,
    WorkbenchTaskDef,
    utc_now,
)
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.runtime.target import normalize_site, target_key
from ecom_crawler.web.app import create_app
from tests.test_execution import RULE_TEMPLATE, fixture_server

logger = logging.getLogger("capacity_drill")

HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}
ORIGINAL_WAIT = DomainLimiter.wait


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(
        description="本地单槽／双槽容量对照演练",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例:\n"
            "  python app/tests/capacity_drill.py --root C:/evidence/workbench\n"
            "  python app/tests/capacity_drill.py --root /tmp/ecom-evidence\n"
        ),
    )
    parser.add_argument(
        "--root",
        type=Path,
        required=True,
        help="证据根目录；脚本会新建 capacity-<时间> 子目录",
    )
    return parser.parse_args(argv)


def build_payloads(proxies: dict[str, str]) -> list[dict]:
    """创建同域两个目标、异域一个目标的本地规则。"""
    payloads = []
    targets = (
        ("one.capacity.test", "/list?p=2"),
        ("one.capacity.test", "/list?p=3"),
        ("two.capacity.test", "/list"),
    )
    for index, (host, suffix) in enumerate(targets, 1):
        origin = f"http://{host}"
        entry = origin + suffix
        proxies.setdefault(host, origin)
        rule = yaml.safe_load(RULE_TEMPLATE.replace("__BASE__", origin))
        rule["rule_id"] = f"capacity-local-{index}"
        rule["site"]["entry_urls"] = [entry]
        rule["discovery"]["entry_url"] = entry
        payloads.append(rule)
    return payloads


def run_round(
    root: Path,
    label: str,
    slots: int,
    payloads: list[dict],
    proxies: dict[str, str],
    *,
    cancel: bool = False,
) -> dict:
    """运行一轮 1／2 槽对照。"""
    case_root = root / label
    if case_root.exists():
        raise FileExistsError(f"round directory already exists: {case_root}")
    case_root.mkdir(parents=True)
    rules = case_root / "rules"
    rules.mkdir()
    store = TaskStore(case_root / "ledger.db")
    nodes: list[tuple[str, str, str | None]] = []
    urls: list[str] = []
    for index, rule in enumerate(payloads):
        entry = rule["site"]["entry_urls"][0]
        urls.append(entry)
        name = f"rule{index}.yaml"
        path = rules / name
        path.write_text(yaml.safe_dump(rule, sort_keys=False), encoding="utf-8")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        identity = target_key(
            normalize_site(entry).site_key, entry, rule["site"]["market"]
        )
        rule_id = rule["rule_id"]
        version = rule["rule_version"]
        store.create_rule_version(
            RuleVersion(
                rule_id=rule_id,
                rule_version=version,
                sha256=digest,
                path=name,
                status="active",
            )
        )
        store.upsert_site_rule(
            SiteRule(
                site_key=identity,
                rule_id=rule_id,
                rule_version=version,
                sha256=digest,
                path=name,
                updated_at=utc_now(),
            )
        )
        node_id = f"n-capacity-{index}"
        now = utc_now()
        host = urlsplit(entry).hostname or ""
        store.create_workbench_task(
            WorkbenchNode(
                node_id=node_id,
                node_type="task",
                name=identity,
                created_at=now,
                updated_at=now,
            ),
            WorkbenchTaskDef(
                node_id=node_id,
                input_url=entry,
                domain=host or identity,
                site_key=identity,
                rule_id=rule_id,
                rule_version=version,
                rule_path=name,
                task_type="product",
                collection_mode="sample",
                market=rule["site"].get("market"),
                language=rule["site"].get("locale"),
                limits={
                    "max_urls": 12,
                    "max_products": 3,
                    "max_seconds": 28,
                },
                proxy=proxies.get(host),
                created_at=now,
                updated_at=now,
            ),
        )
        nodes.append((node_id, entry, identity))

    marks: defaultdict[str, list[float]] = defaultdict(list)

    def timed_wait(limiter: DomainLimiter, url: str) -> None:
        ORIGINAL_WAIT(limiter, url)
        marks[urlsplit(url).hostname or ""].append(round(time.monotonic(), 4))

    with patch.object(DomainLimiter, "wait", timed_wait), TestClient(
        create_app(
            case_root / "ledger.db",
            case_root / "out",
            rules,
            manage_worker=True,
            max_tasks=slots,
            max_browser_tasks=1,
            per_domain_rps=1,
        ),
        headers=HEADERS,
    ) as client:
        started = time.monotonic()
        task_ids: list[str] = []
        for node_id, _entry, _identity in nodes:
            response = client.post(f"/api/workbench/tasks/{node_id}/start", json={})
            assert response.status_code == 202, response.text
            task_ids.append(response.json()["task"]["task_id"])

        peak = 0
        cancel_id: str | None = None
        tasks = []
        while time.monotonic() - started < 42:
            tasks = [task for task in (store.get_task(tid) for tid in task_ids) if task]
            active = [task for task in tasks if task.state == "RUNNING"]
            peak = max(peak, len(active))
            if cancel and cancel_id is None and len(active) == 2:
                cancel_id = active[0].task_id
                response = client.post(f"/api/tasks/{cancel_id}/cancel")
                assert response.status_code == 202, response.text
            if len(tasks) == len(urls) and all(
                task.state in {"FINISHED", "CANCELLED"} for task in tasks
            ):
                break
            time.sleep(0.03)
        elapsed = round(time.monotonic() - started, 3)

        checks: dict[str, dict] = {}
        export_peak = 0
        for index, ((node_id, entry, identity), task_id) in enumerate(
            zip(nodes, task_ids)
        ):
            tracemalloc.start()
            try:
                response = client.get(
                    f"/api/workbench/tasks/{node_id}/export?run_id={task_id}"
                )
                export_peak = max(export_peak, tracemalloc.get_traced_memory()[1])
            finally:
                tracemalloc.stop()
            assert response.status_code == 200, response.text
            export_path = case_root / f"delivery-{index}.zip"
            export_path.write_bytes(response.content)
            with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                products = (
                    list(
                        csv.DictReader(
                            io.StringIO(
                                archive.read("products.csv").decode("utf-8-sig")
                            )
                        )
                    )
                    if "products.csv" in archive.namelist()
                    else []
                )
            task = store.get_task(task_id)
            assert task is not None
            host = urlsplit(entry).hostname
            assert all(
                urlsplit(product["source_url"]).hostname == host
                for product in products
            )
            checks[entry] = {
                "state": task.state,
                "outcome": task.outcome,
                "stop": task.stop_reason,
                "products": sorted(product["source_url"] for product in products),
                "node_id": node_id,
                "site_key": identity,
                "created": task.created_at,
                "started": task.started_at,
                "finished": task.finished_at,
            }

    waits = {
        domain: {
            "requests": len(times),
            "minimum_gap_ms": round(
                1000
                * min(
                    (b - a for a, b in zip(sorted(times), sorted(times)[1:])),
                    default=0,
                )
            ),
        }
        for domain, times in marks.items()
    }
    result = {
        "label": label,
        "slots": slots,
        "elapsed_s": elapsed,
        "peak_running": peak,
        "export_python_peak_bytes": export_peak,
        "limit_waits": waits,
        "tasks": checks,
        "cancel_id": cancel_id,
    }
    (case_root / "summary.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    logger.info(
        "轮次 %s: slots=%s, elapsed=%.2fs, peak=%s, waits=%s",
        label,
        slots,
        elapsed,
        peak,
        waits,
    )
    assert all(
        info["minimum_gap_ms"] >= 950 for info in waits.values() if info["requests"] > 1
    ), waits
    assert peak == slots, result
    assert all(task.state in {"FINISHED", "CANCELLED"} for task in tasks), result
    if cancel:
        assert cancel_id and store.get_task(cancel_id).state == "CANCELLED", result
        assert sum(bool(item["products"]) for item in checks.values()) >= 2, result
    else:
        assert all(item["products"] for item in checks.values()), result
    return {entry: item["products"] for entry, item in checks.items()}


def main() -> int:
    """入口函数：返回进程退出码。"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    args = parse_args()
    root = args.root.resolve() / f"capacity-{time.strftime('%Y%m%d-%H%M%S')}"
    try:
        root.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        logger.error("证据目录已存在: %s", root)
        return 2
    try:
        with ExitStack() as stack:
            proxies: dict[str, str] = {}
            for host in ("one.capacity.test", "two.capacity.test"):
                proxies[host] = stack.enter_context(
                    fixture_server(proxy_origin=f"http://{host}", products=3)
                )
            payloads = build_payloads(proxies)
            rounds = []
            values = []
            for index, slots in enumerate((1, 2, 2, 1), 1):
                label = f"fixture-{index}-{slots}"
                values.append(run_round(root, label, slots, payloads, proxies))
                rounds.append({"label": label, "slots": slots})
            cancel = run_round(root, "fixture-cancel", 2, payloads, proxies, cancel=True)
        assert all(value == values[0] for value in values), values
        report = {
            "root": str(root),
            "rounds": rounds,
            "delivery_urls_equal": True,
            "cancel_round": cancel,
        }
        (root / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        logger.info("容量演练完成: %s", root)
        print(json.dumps({"ok": True, "root": str(root), "rounds": rounds}, ensure_ascii=False))
        return 0
    except Exception:
        logger.exception("容量演练失败: %s", root)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
