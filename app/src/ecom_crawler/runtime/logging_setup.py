"""File logging, rotation and startup records for the local service.

The service is a single-user local app, so the logging setup stays deliberately
small: standard-library handlers, size-based rotation and one JSON line per
startup attempt.  File logging is best-effort; an unwritable directory falls
back to the console instead of blocking the application.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from .redaction import redact_text

DEFAULT_MAX_BYTES = 10 * 1024 * 1024
DEFAULT_BACKUP_COUNT = 5
DEFAULT_STARTUP_MAX_BYTES = 1024 * 1024
DEFAULT_STARTUP_BACKUP_COUNT = 3
RUN_ID_FORMAT = "%Y%m%d-%H%M%S"


def utc_now() -> str:
    return (
        datetime.now(UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def default_log_dir(db_path: str | Path) -> Path:
    """Return ``<db parent>/logs`` without requiring the DB to exist yet."""

    return Path(db_path).expanduser().resolve().parent / "logs"


def resolve_log_dir(
    db_path: str | Path,
    explicit: str | Path | None = None,
) -> Path:
    raw = explicit if explicit not in (None, "") else os.environ.get("ECOM_LOG_DIR")
    if raw not in (None, ""):
        return Path(str(raw)).expanduser().resolve()
    return default_log_dir(db_path)


@dataclass(frozen=True)
class LogPaths:
    log_dir: Path
    app: Path
    access: Path
    startup: Path


def default_log_paths(db_path: str | Path, log_dir: str | Path | None = None) -> LogPaths:
    directory = resolve_log_dir(db_path, log_dir)
    return LogPaths(
        log_dir=directory,
        app=directory / "app.log",
        access=directory / "access.log",
        startup=directory / "startup.ndjson",
    )


def new_run_id() -> str:
    return (
        datetime.now(UTC).strftime(RUN_ID_FORMAT)
        + "-"
        + uuid.uuid4().hex[:6]
    )


class StartupRecorder:
    """Append structured startup records to a size-bounded NDJSON file."""

    def __init__(
        self,
        path: str | Path,
        *,
        run_id: str | None = None,
        max_bytes: int = DEFAULT_STARTUP_MAX_BYTES,
        backup_count: int = DEFAULT_STARTUP_BACKUP_COUNT,
    ) -> None:
        self.path = Path(path)
        self.run_id = run_id or new_run_id()
        self.max_bytes = max(1024, int(max_bytes))
        self.backup_count = max(1, int(backup_count))
        self.started = False
        self.stopped = False
        self.failed = False
        self._lock = threading.Lock()

    def record(self, event: str, **fields: Any) -> None:
        payload: dict[str, Any] = {
            "ts": utc_now(),
            "run_id": self.run_id,
            "event": str(event),
        }
        payload.update(fields)
        try:
            line = (
                json.dumps(
                    payload,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    default=str,
                )
                + "\n"
            )
        except (TypeError, ValueError):
            return
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                encoded = line.encode("utf-8")
                try:
                    current = self.path.stat().st_size
                except OSError:
                    current = 0
                if current and current + len(encoded) > self.max_bytes:
                    self._rotate_locked()
                with self.path.open("a", encoding="utf-8", newline="\n") as handle:
                    handle.write(line)
                if event == "started":
                    self.started = True
                elif event == "stopped":
                    self.stopped = True
                elif event == "failed":
                    self.failed = True
            except OSError as exc:
                print(
                    f"warning: startup record disabled ({self.path}): {exc}",
                    file=sys.stderr,
                )

    def _rotate_locked(self) -> None:
        base = self.path
        for index in range(self.backup_count - 1, 0, -1):
            source = base.with_name(f"{base.name}.{index}")
            target = base.with_name(f"{base.name}.{index + 1}")
            if source.is_file():
                try:
                    source.replace(target)
                except OSError:
                    pass
        try:
            base.replace(base.with_name(f"{base.name}.1"))
        except OSError:
            pass


class UtcFormatter(logging.Formatter):
    """UTC timestamps plus best-effort redaction for every formatted line."""

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        moment = datetime.fromtimestamp(record.created, UTC)
        return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def format(self, record: logging.LogRecord) -> str:
        return redact_text(super().format(record))


class AccessFormatter(UtcFormatter):
    """Format uvicorn access records without losing the timestamp."""

    def format(self, record: logging.LogRecord) -> str:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 5:
            client, method, path, version, status = args[:5]
            text = (
                f"{self.formatTime(record)} {client} "
                f'"{method} {path} HTTP/{version}" {status}'
            )
            return redact_text(text)
        return super().format(record)


class RunContextFilter(logging.Filter):
    def __init__(self, run_id: str) -> None:
        super().__init__()
        self.run_id = run_id

    def filter(self, record: logging.LogRecord) -> bool:
        record.run_id = self.run_id
        return True


@dataclass
class LoggingHandle:
    paths: LogPaths
    level: int
    access_log: bool
    startup: StartupRecorder
    app_handler: logging.Handler | None = None
    access_handler: logging.Handler | None = None
    console_handler: logging.Handler | None = None
    _handlers: list[logging.Handler] = field(default_factory=list)
    _logger_state: dict[str, tuple[int, bool]] = field(default_factory=dict)
    _closed: bool = False

    @property
    def run_id(self) -> str:
        return self.startup.run_id

    @property
    def file_logging(self) -> bool:
        return self.app_handler is not None

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for name, (level, propagate) in self._logger_state.items():
            logger = logging.getLogger(name)
            for handler in self._handlers:
                try:
                    logger.removeHandler(handler)
                except ValueError:
                    pass
            logger.setLevel(level)
            logger.propagate = propagate
        for handler in self._handlers:
            try:
                handler.flush()
            except OSError:
                pass
            try:
                handler.close()
            except OSError:
                pass
        self._handlers.clear()


def _file_handler(
    path: Path,
    *,
    max_bytes: int,
    backup_count: int,
    formatter: logging.Formatter,
) -> RotatingFileHandler:
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        path,
        maxBytes=max(1024, int(max_bytes)),
        backupCount=max(1, int(backup_count)),
        encoding="utf-8",
        delay=False,
    )
    handler.setFormatter(formatter)
    handler.setLevel(logging.NOTSET)
    return handler


def _level_value(level: str | int | None) -> int:
    if isinstance(level, int):
        return level
    name = str(level or "INFO").strip().upper()
    value = getattr(logging, name, None)
    return value if isinstance(value, int) else logging.INFO


def configure_logging(
    *,
    db_path: str | Path,
    log_dir: str | Path | None = None,
    level: str | int | None = None,
    access_log: bool | None = None,
    max_bytes: int | None = None,
    backup_count: int | None = None,
    startup_max_bytes: int | None = None,
    startup_backup_count: int | None = None,
    console: bool = True,
) -> LoggingHandle:
    """Configure application, uvicorn and access loggers.

    The caller should treat an exception from this function as a signal to
    continue with uvicorn's default logging.  Most filesystem failures are
    already downgraded to console-only inside the function.
    """

    paths = default_log_paths(db_path, log_dir)
    paths.log_dir.mkdir(parents=True, exist_ok=True)
    level_value = _level_value(
        level if level is not None else os.environ.get("ECOM_LOG_LEVEL")
    )
    if access_log is None:
        access_log = os.environ.get("ECOM_ACCESS_LOG", "1") != "0"
    max_bytes = max_bytes or int(
        os.environ.get("ECOM_LOG_MAX_MB", "10")
    ) * 1024 * 1024
    backup_count = backup_count or int(os.environ.get("ECOM_LOG_BACKUPS", "5"))
    startup_max_bytes = startup_max_bytes or DEFAULT_STARTUP_MAX_BYTES
    startup_backup_count = startup_backup_count or DEFAULT_STARTUP_BACKUP_COUNT

    startup = StartupRecorder(
        paths.startup,
        max_bytes=startup_max_bytes,
        backup_count=startup_backup_count,
    )
    run_filter = RunContextFilter(startup.run_id)
    formatter = UtcFormatter(
        "%(asctime)s %(levelname)s %(name)s [%(run_id)s] %(message)s"
    )
    access_formatter = AccessFormatter(
        "%(asctime)s %(levelname)s %(name)s [%(run_id)s] %(message)s"
    )
    console_handler: logging.Handler | None = None
    app_handler: logging.Handler | None = None
    access_handler: logging.Handler | None = None

    if console:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setFormatter(formatter)
        console_handler.addFilter(run_filter)
        console_handler.setLevel(level_value)

    try:
        app_handler = _file_handler(
            paths.app,
            max_bytes=max_bytes,
            backup_count=backup_count,
            formatter=formatter,
        )
        app_handler.addFilter(run_filter)
        app_handler.setLevel(level_value)
    except OSError as exc:
        print(f"warning: file logging disabled ({paths.app}): {exc}", file=sys.stderr)
        app_handler = None

    if access_log and app_handler is not None:
        try:
            access_handler = _file_handler(
                paths.access,
                max_bytes=max_bytes,
                backup_count=backup_count,
                formatter=access_formatter,
            )
            access_handler.addFilter(run_filter)
            access_handler.setLevel(logging.INFO)
        except OSError as exc:
            print(
                f"warning: access logging disabled ({paths.access}): {exc}",
                file=sys.stderr,
            )
            access_handler = None

    handle = LoggingHandle(
        paths=paths,
        level=level_value,
        access_log=access_handler is not None,
        startup=startup,
        app_handler=app_handler,
        access_handler=access_handler,
        console_handler=console_handler,
    )
    app_handlers = [
        handler for handler in (console_handler, app_handler) if handler is not None
    ]
    access_handlers = [access_handler] if access_handler is not None else []

    def attach(name: str, handlers: list[logging.Handler], logger_level: int) -> None:
        logger = logging.getLogger(name)
        handle._logger_state[name] = (logger.level, logger.propagate)
        for handler in handlers:
            logger.addHandler(handler)
            if handler not in handle._handlers:
                handle._handlers.append(handler)
        logger.setLevel(logger_level)
        logger.propagate = False

    attach("ecom_crawler", app_handlers, level_value)
    attach("uvicorn", app_handlers, level_value)
    attach("uvicorn.error", app_handlers, level_value)
    attach(
        "uvicorn.access",
        access_handlers,
        logging.INFO if access_handlers else logging.WARNING,
    )
    return handle
