"""Private subscription account storage and bounded usage history.

Keys live in a private JSON file next to the task ledger, following the same
boundary as proxy credentials. They are never returned to the browser after a
save; API responses only expose a masked hint.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .models import (
    SubscriptionError,
    mask_key,
    utc_now,
    validate_key,
    validate_label,
    validate_provider,
)

HISTORY_RETENTION_DAYS = 7
HISTORY_MAX_SAMPLES = 2000
HEALTH_RETENTION_DAYS = 7
HEALTH_MAX_ENTRIES = 500


class SubscriptionStore:
    """Read and write subscription accounts plus per-account history."""

    def __init__(self, base_dir: Path | str, *, read_only: bool = False) -> None:
        self.base_dir = Path(base_dir)
        self.accounts_path = self.base_dir / "accounts.json"
        self.history_dir = self.base_dir / "history"
        self.health_dir = self.base_dir / "health"
        self.read_only = read_only
        self._lock = threading.RLock()
        self._data: dict[str, Any] | None = None

    # ------------------------------------------------------------------
    # Accounts
    # ------------------------------------------------------------------
    def _load(self) -> dict[str, Any]:
        if self._data is not None:
            return self._data
        if not self.accounts_path.exists():
            self._data = {"version": 1, "accounts": []}
            return self._data
        try:
            raw = json.loads(self.accounts_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SubscriptionError(
                "config_invalid", "无法读取订阅账号配置，请检查本地数据目录"
            ) from exc
        if not isinstance(raw, dict):
            raise SubscriptionError("config_invalid", "订阅账号配置格式不正确")
        accounts = raw.get("accounts")
        if accounts is None:
            accounts = []
        if not isinstance(accounts, list):
            raise SubscriptionError("config_invalid", "订阅账号列表格式不正确")
        cleaned: list[dict[str, Any]] = []
        for item in accounts:
            if not isinstance(item, dict):
                continue
            account_id = str(item.get("id") or "").strip()
            provider = str(item.get("provider") or "").strip()
            key = str(item.get("key") or "")
            if not account_id or not provider or not key:
                continue
            cleaned.append(
                {
                    "id": account_id,
                    "provider": provider,
                    "label": str(item.get("label") or "未命名账号"),
                    "key": key,
                    "created_at": str(item.get("created_at") or utc_now()),
                    "updated_at": str(item.get("updated_at") or utc_now()),
                    "snapshot": item.get("snapshot"),
                    "error": item.get("error"),
                    "opencode_credential_id": str(
                        item.get("opencode_credential_id") or ""
                    )
                    or None,
                    "opencode_integration": str(
                        item.get("opencode_integration") or ""
                    )
                    or None,
                    "opencode_synced_at": str(item.get("opencode_synced_at") or "")
                    or None,
                    "opencode_origin": str(item.get("opencode_origin") or "")
                    or None,
                }
            )
        self._data = {"version": 1, "accounts": cleaned}
        return self._data

    def _write(self, data: dict[str, Any]) -> None:
        if self.read_only:
            raise SubscriptionError("read_only", "只读模式不能修改订阅账号")
        self.accounts_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=self.accounts_path.parent,
            prefix=f".{self.accounts_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            try:
                os.chmod(temp_path, 0o600)
            except OSError:
                pass
            temp_path.replace(self.accounts_path)
        finally:
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError:
                    pass
        self._data = data

    def _raw_account(self, account_id: str) -> dict[str, Any]:
        for account in self._load()["accounts"]:
            if account["id"] == account_id:
                return account
        raise SubscriptionError("not_found", "订阅账号不存在", status_code=404)

    def raw_accounts(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self._load()["accounts"]]

    def public_accounts(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._public(item) for item in self._load()["accounts"]]

    def public_account(self, account_id: str) -> dict[str, Any]:
        with self._lock:
            return self._public(self._raw_account(account_id))

    def get_account(self, account_id: str) -> dict[str, Any]:
        with self._lock:
            return dict(self._raw_account(account_id))

    def add_account(self, provider: str, label: str, key: str) -> dict[str, Any]:
        provider = validate_provider(provider)
        label = validate_label(label)
        key = validate_key(key, provider)
        with self._lock:
            data = self._load()
            now = utc_now()
            account = {
                "id": uuid.uuid4().hex,
                "provider": provider,
                "label": label,
                "key": key,
                "created_at": now,
                "updated_at": now,
                "snapshot": None,
                "error": None,
                "opencode_credential_id": None,
                "opencode_integration": None,
                "opencode_synced_at": None,
                "opencode_origin": None,
            }
            data = {
                "version": 1,
                "accounts": [*data["accounts"], account],
            }
            self._write(data)
            return dict(account)

    def update_account(
        self,
        account_id: str,
        *,
        label: str | None = None,
        key: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        with self._lock:
            data = self._load()
            account = self._raw_account(account_id)
            next_account = dict(account)
            if label is not None:
                next_account["label"] = validate_label(label)
            key_changed = key is not None
            if key is not None:
                next_account["key"] = validate_key(key, str(account["provider"]))
            next_account["updated_at"] = utc_now()
            accounts = [
                next_account if item["id"] == account_id else item for item in data["accounts"]
            ]
            self._write({"version": 1, "accounts": accounts})
            return dict(next_account), key_changed

    def delete_account(self, account_id: str) -> None:
        with self._lock:
            data = self._load()
            self._raw_account(account_id)
            self._write(
                {
                    "version": 1,
                    "accounts": [item for item in data["accounts"] if item["id"] != account_id],
                }
            )
            self._history_path(account_id).unlink(missing_ok=True)
            self._health_path(account_id).unlink(missing_ok=True)

    def find_by_key(self, provider: str, key: str) -> dict[str, Any] | None:
        with self._lock:
            for account in self._load()["accounts"]:
                if account["provider"] == provider and account["key"] == key:
                    return dict(account)
        return None

    def set_opencode_link(
        self,
        account_id: str,
        *,
        credential_id: str,
        integration: str,
        origin: str,
    ) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            self._raw_account(account_id)
            accounts: list[dict[str, Any]] = []
            updated: dict[str, Any] | None = None
            for item in data["accounts"]:
                if item["id"] != account_id:
                    accounts.append(item)
                    continue
                updated = {
                    **item,
                    "opencode_credential_id": credential_id,
                    "opencode_integration": integration,
                    "opencode_synced_at": utc_now(),
                    "opencode_origin": origin,
                    "updated_at": utc_now(),
                }
                accounts.append(updated)
            self._write({"version": 1, "accounts": accounts})
            return dict(updated or {})

    def clear_opencode_link(self, account_id: str) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            self._raw_account(account_id)
            accounts: list[dict[str, Any]] = []
            updated: dict[str, Any] | None = None
            for item in data["accounts"]:
                if item["id"] != account_id:
                    accounts.append(item)
                    continue
                updated = {
                    **item,
                    "opencode_credential_id": None,
                    "opencode_integration": None,
                    "opencode_synced_at": None,
                    "opencode_origin": None,
                    "updated_at": utc_now(),
                }
                accounts.append(updated)
            self._write({"version": 1, "accounts": accounts})
            return dict(updated or {})

    def set_result(
        self,
        account_id: str,
        *,
        snapshot: dict[str, Any] | None = None,
        error: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            self._raw_account(account_id)
            accounts: list[dict[str, Any]] = []
            updated: dict[str, Any] | None = None
            for item in data["accounts"]:
                if item["id"] != account_id:
                    accounts.append(item)
                    continue
                updated = {
                    **item,
                    "snapshot": snapshot if snapshot is not None else item.get("snapshot"),
                    "error": error,
                    "updated_at": utc_now(),
                }
                accounts.append(updated)
            self._write({"version": 1, "accounts": accounts})
            return dict(updated or {})

    def _public(self, account: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": account["id"],
            "provider": account["provider"],
            "label": account["label"],
            "key_hint": mask_key(str(account.get("key") or "")),
            "key_set": bool(account.get("key")),
            "created_at": account.get("created_at"),
            "updated_at": account.get("updated_at"),
            "snapshot": account.get("snapshot"),
            "error": account.get("error"),
            "opencode": {
                "credential_id": account.get("opencode_credential_id"),
                "integration": account.get("opencode_integration"),
                "synced_at": account.get("opencode_synced_at"),
                "origin": account.get("opencode_origin"),
            },
        }

    # ------------------------------------------------------------------
    # History
    # ------------------------------------------------------------------
    def _history_path(self, account_id: str) -> Path:
        return self.history_dir / f"{account_id}.json"

    def _read_history(self, account_id: str) -> list[dict[str, Any]]:
        path = self._history_path(account_id)
        if not path.exists():
            return []
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        samples = raw.get("samples") if isinstance(raw, dict) else raw
        if not isinstance(samples, list):
            return []
        return [item for item in samples if isinstance(item, dict)]

    def history(self, account_id: str, *, hours: int = 24) -> list[dict[str, Any]]:
        cutoff = datetime.now(UTC) - timedelta(hours=max(1, int(hours)))
        with self._lock:
            self._raw_account(account_id)
            samples = self._read_history(account_id)
        result: list[dict[str, Any]] = []
        for item in samples:
            captured_at = _parse_iso(item.get("captured_at"))
            if captured_at is not None and captured_at >= cutoff:
                result.append(item)
        return result

    def append_history(self, account_id: str, snapshot: dict[str, Any]) -> None:
        if self.read_only:
            return
        cutoff = datetime.now(UTC) - timedelta(days=HISTORY_RETENTION_DAYS)
        with self._lock:
            self._raw_account(account_id)
            samples = self._read_history(account_id)
            samples.append(
                {
                    "captured_at": snapshot.get("captured_at") or utc_now(),
                    "provider": snapshot.get("provider"),
                    "windows": [
                        {
                            "key": item.get("key"),
                            "used_percent": item.get("used_percent"),
                        }
                        for item in snapshot.get("windows", [])
                        if isinstance(item, dict)
                    ],
                }
            )
            kept: list[dict[str, Any]] = []
            for item in samples:
                captured_at = _parse_iso(item.get("captured_at"))
                if captured_at is not None and captured_at >= cutoff:
                    kept.append(item)
            if len(kept) > HISTORY_MAX_SAMPLES:
                kept = kept[-HISTORY_MAX_SAMPLES:]
            self._write_history(account_id, kept)

    def clear_history(self, account_id: str) -> None:
        if self.read_only:
            raise SubscriptionError("read_only", "只读模式不能修改订阅历史")
        with self._lock:
            self._raw_account(account_id)
            self._history_path(account_id).unlink(missing_ok=True)

    def _write_history(self, account_id: str, samples: list[dict[str, Any]]) -> None:
        self.history_dir.mkdir(parents=True, exist_ok=True)
        path = self._history_path(account_id)
        payload = json.dumps({"version": 1, "samples": samples}, ensure_ascii=False) + "\n"
        self._atomic_write(path, payload, self.history_dir)

    # ------------------------------------------------------------------
    # Model health
    # ------------------------------------------------------------------
    def _health_path(self, account_id: str) -> Path:
        return self.health_dir / f"{account_id}.json"

    def _read_health(self, account_id: str) -> dict[str, dict[str, dict[str, Any]]]:
        path = self._health_path(account_id)
        if not path.exists():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        models = raw.get("models") if isinstance(raw, dict) else None
        if not isinstance(models, dict):
            return {}
        cleaned: dict[str, dict[str, dict[str, Any]]] = {}
        for model_id, variants in models.items():
            if not isinstance(variants, dict):
                continue
            rows: dict[str, dict[str, Any]] = {}
            for variant, result in variants.items():
                if isinstance(result, dict) and isinstance(result.get("checked_at"), str):
                    # Older files used an empty key for the provider default;
                    # normalise it so the public JSON never carries an empty
                    # object property name.
                    key = "default" if str(variant) == "" else str(variant)
                    rows[key] = result
            if rows:
                cleaned[str(model_id)] = rows
        return cleaned

    def health(self, account_id: str) -> dict[str, dict[str, dict[str, Any]]]:
        cutoff = datetime.now(UTC) - timedelta(days=HEALTH_RETENTION_DAYS)
        with self._lock:
            self._raw_account(account_id)
            data = self._read_health(account_id)
        result: dict[str, dict[str, dict[str, Any]]] = {}
        for model_id, variants in data.items():
            rows: dict[str, dict[str, Any]] = {}
            for variant, value in variants.items():
                checked = _parse_iso(value.get("checked_at"))
                if checked is not None and checked >= cutoff:
                    rows[variant] = value
            if rows:
                result[model_id] = rows
        return result

    def set_health(
        self,
        account_id: str,
        model_id: str,
        variant: str,
        result: dict[str, Any],
    ) -> None:
        if self.read_only:
            raise SubscriptionError("read_only", "只读模式不能保存模型测试结果")
        cutoff = datetime.now(UTC) - timedelta(days=HEALTH_RETENTION_DAYS)
        with self._lock:
            self._raw_account(account_id)
            data = self._read_health(account_id)
            variants = data.setdefault(model_id, {})
            variants[variant or "default"] = result
            pruned: dict[str, dict[str, dict[str, Any]]] = {}
            entries: list[tuple[str, str, datetime]] = []
            for current_model, current_variants in data.items():
                rows: dict[str, dict[str, Any]] = {}
                for current_variant, current in current_variants.items():
                    checked = _parse_iso(current.get("checked_at"))
                    if checked is None or checked < cutoff:
                        continue
                    rows[current_variant] = current
                    entries.append((current_model, current_variant, checked))
                if rows:
                    pruned[current_model] = rows
            data = pruned
            if len(entries) > HEALTH_MAX_ENTRIES:
                keep = {
                    (model, variant)
                    for model, variant, _ in sorted(
                        entries, key=lambda item: item[2]
                    )[-HEALTH_MAX_ENTRIES:]
                }
                data = {
                    model: {
                        variant: value
                        for variant, value in variants.items()
                        if (model, variant) in keep
                    }
                    for model, variants in data.items()
                }
                data = {model: rows for model, rows in data.items() if rows}
            self._write_health(account_id, data)

    def clear_health(self, account_id: str) -> None:
        if self.read_only:
            return
        with self._lock:
            self._raw_account(account_id)
            self._health_path(account_id).unlink(missing_ok=True)

    def _write_health(
        self, account_id: str, models: dict[str, dict[str, dict[str, Any]]]
    ) -> None:
        self.health_dir.mkdir(parents=True, exist_ok=True)
        path = self._health_path(account_id)
        payload = json.dumps({"version": 1, "models": models}, ensure_ascii=False) + "\n"
        self._atomic_write(path, payload, self.health_dir)

    @staticmethod
    def _atomic_write(path: Path, payload: str, directory: Path) -> None:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=directory,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            try:
                os.chmod(temp_path, 0o600)
            except OSError:
                pass
            temp_path.replace(path)
        finally:
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError:
                    pass


def _parse_iso(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)
