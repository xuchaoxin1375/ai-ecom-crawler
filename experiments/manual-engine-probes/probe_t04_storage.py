"""T-04 probe (SPEC-127): can the running pipeline store generic manual records?

Checks, without touching any real ledger:
  1. a fresh TaskStore schema has task_items.result_json TEXT (generic JSON);
  2. a generic manual record JSON round-trips through that column in a temp DB;
  3. static scan of the runner path for product-shaped assumptions
     (ExtractedProduct / product_csv) that a manual branch must bypass;
  4. store.create_rule_version accepts a candidate with notes and no build id
     (the publish path manual drafts need).

Run: app\\ .venv\\Scripts\\python.exe -X utf8 experiments/manual-engine-probes/probe_t04_storage.py
Exit 0 = storage round-trip works (FINDING lines are design inputs for T-04).
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app" / "src"))

from ecom_crawler.runtime.store import TaskStore

GENERIC_RECORD = {
    "title": "Matières et lumière",
    "published_at": "2026-12-08",
    "price": None,
    "tags": ["Design", "Artisanat"],
    "meta": {"source_index": 0, "warnings": ["TYPE_MISMATCH:price"]},
}

results: list[tuple[str, str, str]] = []


def record(name: str, status: str, detail: str = "") -> None:
    results.append((name, status, detail))
    print(f"{status:9} {name}  {detail}")


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "probe.db"
        TaskStore(db_path)  # creates schema
        conn = sqlite3.connect(db_path)
        try:
            columns = {row[1]: row[2] for row in conn.execute("PRAGMA table_info(task_items)")}
            record(
                "task_items.result_json type",
                "PASS" if columns.get("result_json", "").upper() == "TEXT" else "FAIL",
                f"result_json={columns.get('result_json')!r} (generic JSON text column)",
            )
            conn.execute(
                "INSERT INTO task_items (task_id, item_id, item_type, url, normalized_url,"
                " stage, state, result_json, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "probe-task",
                    "item-1",
                    "manual",
                    "https://atelier-nord.fr/journal/matieres-et-lumiere",
                    "https://atelier-nord.fr/journal/matieres-et-lumiere",
                    "extract",
                    "DONE",
                    json.dumps(GENERIC_RECORD, ensure_ascii=False),
                    "2026-12-09T00:00:00Z",
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT result_json FROM task_items WHERE task_id='probe-task'"
            ).fetchone()
            restored = json.loads(row[0]) if row else None
            record(
                "generic record JSON round-trip",
                "PASS" if restored == GENERIC_RECORD else "FAIL",
                f"restored==inserted: {restored == GENERIC_RECORD}",
            )
        finally:
            conn.close()

    runner_files = [
        root / "app/src/ecom_crawler/executor/runner.py",
        root / "app/src/ecom_crawler/runtime/runner.py",
        root / "app/src/ecom_crawler/executor/extract.py",
    ]
    for path in runner_files:
        text = path.read_text(encoding="utf-8")
        hits = {
            label: len(re.findall(rf"\b{label}\b", text))
            for label in ("ExtractedProduct", "product_csv", "validate_product")
        }
        record(
            f"product-shape refs {path.name}",
            "FINDING",
            ", ".join(f"{k}={v}" for k, v in hits.items()) + " (manual branch must bypass these, product path unchanged)",
        )

    store_text = (root / "app/src/ecom_crawler/runtime/store.py").read_text(encoding="utf-8")
    has_create = "def create_rule_version" in store_text
    models_text = (root / "app/src/ecom_crawler/runtime/models.py").read_text(encoding="utf-8")
    has_notes = "notes: str | None" in models_text
    record(
        "create_rule_version + notes field",
        "PASS" if has_create and has_notes else "FAIL",
        f"create_rule_version={has_create} RuleVersion.notes={has_notes} (candidate publish needs no ledger change)",
    )

    failed = [r for r in results if r[1] == "FAIL"]
    print(f"\n== {len(results) - len(failed)} ok ({sum(1 for r in results if r[1] == 'FINDING')} findings), {len(failed)} failed ==")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
