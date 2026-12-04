"""Harness adapter interface and the v1 OpenCode implementation."""

from __future__ import annotations

import logging
import os
import threading
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .contracts import HarnessCapabilities, HarnessDescriptor
from .dependencies import DependencyPolicy, DependencyRequest
from .models import BuildTask, HarnessEvent, utc_now
from .opencode import (
    OpenCodeClient,
    OpenCodeHttpError,
    OpenCodeServer,
    opencode_session_url,
    opencode_web_base_url,
)
from .opencode_events import normalize_event
from .trace import summarize_tool_change, summarize_tool_write
from .workspace import BuildWorkspace

ADAPTER_VERSION = "opencode-http/0.1"
OPENCODE_DESCRIPTOR = HarnessDescriptor(
    id="opencode",
    label="OpenCode",
    capabilities=HarnessCapabilities(
        pause_mode="tool_boundary",
        permissions="native_ask",
        dependency_requests=True,
        continue_session=True,
        fork_session=True,
        adopt_session=True,
        model_discovery=True,
        model_probe=True,
        session_link=True,
        usage=True,
    ),
)
TERMINAL_STATES = {"CANCELLED", "FINISHED"}
logger = logging.getLogger(__name__)


def _tool_part_input(
    messages: list[dict[str, Any]], call_id: str
) -> tuple[str, Any] | None:
    for message in messages:
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        parts = content if isinstance(content, list) else message.get("parts")
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict) or part.get("type") != "tool":
                continue
            part_id = str(
                part.get("id")
                or part.get("callID")
                or part.get("call_id")
                or ""
            )
            if part_id != call_id:
                continue
            state = part.get("state")
            state = state if isinstance(state, dict) else {}
            return str(part.get("name") or ""), state.get("input")
    return None


def tool_change_from_messages(
    messages: list[dict[str, Any]],
    call_id: str,
    tool_name: str | None = None,
) -> dict[str, Any] | None:
    """Recover a full edit diff from persisted session messages.

    The live ``session.tool.input.ended`` event only carries the summarized
    input (``oldString_chars``/``newString_chars``), while the session part keeps
    the full strings.  This helper reads the matching tool part and reuses the
    same bounded diff builder as the trace.
    """

    found = _tool_part_input(messages, call_id)
    if found is None:
        return None
    part_name, input_value = found
    return summarize_tool_change(tool_name or part_name, input_value)


def tool_write_from_messages(
    messages: list[dict[str, Any]],
    call_id: str,
    tool_name: str | None = None,
) -> dict[str, Any] | None:
    """Recover a bounded write preview from persisted session messages."""

    found = _tool_part_input(messages, call_id)
    if found is None:
        return None
    part_name, input_value = found
    return summarize_tool_write(tool_name or part_name, input_value)


def attach_tool_change(
    client: Any,
    session_id: str,
    event: HarnessEvent,
    *,
    tool_name: str | None = None,
    limit: int = 10,
) -> None:
    """Attach a full edit diff to a finished live tool event.

    Failures are deliberately non-fatal: the live timeline keeps its summarized
    row and the trace remains authoritative.
    """

    call_id = str(event.data.get("call_id") or "")
    if not call_id:
        return
    try:
        messages = client.messages(session_id, limit=limit)
        change = tool_change_from_messages(messages, call_id, tool_name)
    except Exception:
        # Live enrichment must not break the build; the trace still has the diff.
        logger.debug("could not enrich tool change for %s", call_id, exc_info=True)
        return
    if change is not None:
        event.data["change"] = change


def attach_tool_write(
    client: Any,
    session_id: str,
    event: HarnessEvent,
    *,
    tool_name: str | None = None,
    limit: int = 10,
) -> None:
    """Attach a bounded write preview to a finished live tool event."""

    call_id = str(event.data.get("call_id") or "")
    if not call_id:
        return
    try:
        messages = client.messages(session_id, limit=limit)
        write = tool_write_from_messages(messages, call_id, tool_name)
    except Exception:
        # Live enrichment must not break the build; the trace still has it.
        logger.debug("could not enrich tool write for %s", call_id, exc_info=True)
        return
    if write is not None:
        event.data["write"] = write


def _same_directory(left: str | Path, right: str | Path) -> bool:
    try:
        left_path = Path(left).resolve()
        right_path = Path(right).resolve()
    except OSError:
        left_path = Path(os.path.abspath(str(left)))
        right_path = Path(os.path.abspath(str(right)))
    return os.path.normcase(str(left_path)) == os.path.normcase(str(right_path))


def _session_title(task: BuildTask) -> str:
    """Prefer the host-provided human title, keeping the old fallback."""
    title = task.extra.get("session_title")
    if isinstance(title, str) and title.strip():
        return title.strip()[:120]
    return f"Build {task.build_id}"


class HarnessStateError(ValueError):
    """Raised when a build operation is invalid for the current state."""


class HarnessUnsupportedError(NotImplementedError):
    """Raised for contract methods that are intentionally not wired yet."""


@dataclass
class BuildSession:
    build_id: str
    state: str
    workspace: BuildWorkspace
    session_id: str | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    model: dict[str, Any] | None = None
    harness: dict[str, Any] = field(default_factory=dict)
    outcome: str | None = None
    error: str | None = None

    @property
    def terminal(self) -> bool:
        return self.state in TERMINAL_STATES

    def to_dict(self) -> dict[str, Any]:
        return {
            "build_id": self.build_id,
            "state": self.state,
            "session_id": self.session_id,
            "workspace": str(self.workspace.root),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "model": self.model,
            "harness": self.harness,
            "outcome": self.outcome,
            "error": self.error,
        }


class HarnessAdapter(ABC):
    """BuildService's only harness dependency (ADR 0005/0006)."""

    @property
    def descriptor(self) -> HarnessDescriptor:
        """Capabilities visible to orchestration and the UI."""
        return HarnessDescriptor(id="unknown", label="Agent Harness")

    def session_link(self, build_id: str) -> str | None:
        """Return an external session URL when the harness exposes one."""
        return None

    @abstractmethod
    def start_build(self, task: BuildTask) -> BuildSession:
        raise NotImplementedError

    def start_build_from_fork(
        self, task: BuildTask, *, source_session_id: str
    ) -> BuildSession:
        raise HarnessUnsupportedError(
            "this adapter cannot start a build from a forked session"
        )

    @abstractmethod
    def send_prompt(self, build_id: str, text: str) -> dict[str, Any]:
        raise NotImplementedError

    def continue_prompt(self, build_id: str, text: str) -> dict[str, Any]:
        """Send another prompt to a finished session when the adapter supports it."""
        raise HarnessUnsupportedError(
            "this adapter cannot continue a finished build session"
        )

    @abstractmethod
    def stream_events(self, build_id: str) -> Iterator[HarnessEvent]:
        raise NotImplementedError

    @abstractmethod
    def reply_permission(
        self,
        build_id: str,
        request_id: str,
        decision: str,
        *,
        message: str | None = None,
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    def list_permissions(self, build_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def request_dependency(
        self,
        build_id: str,
        request: dict[str, Any],
        *,
        approved: bool = False,
    ) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def pause(self, build_id: str) -> BuildSession:
        raise NotImplementedError

    @abstractmethod
    def resume(self, build_id: str) -> BuildSession:
        raise NotImplementedError

    def adopt_build(
        self,
        build_id: str,
        *,
        session_id: str,
        workspace: BuildWorkspace,
        model: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> BuildSession:
        """Re-attach a persisted conversation after a host restart.

        Adapters that keep conversations only in memory cannot support this and
        should leave the default.  The returned session is ended and
        ``interrupted``; the caller decides whether to prompt it again.
        """
        raise HarnessUnsupportedError(
            "this adapter cannot re-attach a persisted build session"
        )

    def detach(self, build_id: str) -> BuildSession:
        """Release a session without deleting its remote conversation."""
        return self.cancel(build_id)

    def shutdown(self) -> None:
        """Stop adapter-owned processes without deleting persisted sessions."""

    @abstractmethod
    def cancel(self, build_id: str) -> BuildSession:
        raise NotImplementedError

    @abstractmethod
    def collect_artifacts(self, build_id: str) -> dict[str, str]:
        raise NotImplementedError

    @abstractmethod
    def close(self, build_id: str) -> BuildSession:
        raise NotImplementedError

    def usage(self, build_id: str) -> dict[str, Any] | None:
        """Return cumulative session token/cost usage when the adapter can."""
        return None


class OpenCodeHttpAdapter(HarnessAdapter):
    """v1 adapter: one ``opencode serve`` process per adapter instance."""

    descriptor = OPENCODE_DESCRIPTOR

    def session_link(self, build_id: str) -> str | None:
        session = self.sessions.get(build_id)
        if session is None or not session.session_id:
            return None
        base_url = opencode_web_base_url()
        if not base_url:
            return None
        return opencode_session_url(base_url, session.session_id)

    def __init__(
        self,
        workspace_root: str | Path,
        *,
        server: OpenCodeServer | None = None,
        client: OpenCodeClient | None = None,
        model: dict[str, Any] | None = None,
        permissions: list[dict[str, Any]] | None = None,
        event_timeout: float | None = None,
        pause_gate: bool = True,
        dependency_tool: bool = True,
        dependency_policy: DependencyPolicy | None = None,
        capture_reasoning: bool = False,
    ) -> None:
        if server is not None and client is not None:
            raise ValueError("pass server or client, not both")
        self.workspace_root = Path(workspace_root).resolve()
        self.server = server
        self.client = client
        self.model = model
        self.permissions = permissions
        self.event_timeout = event_timeout
        self.pause_gate = pause_gate
        self.dependency_tool = dependency_tool
        self.dependency_policy = dependency_policy
        self.capture_reasoning = capture_reasoning
        self.sessions: dict[str, BuildSession] = {}
        self._lock = threading.RLock()
        self._owns_server = client is None

    def _ensure_client(self, *, cwd: Path | None = None) -> OpenCodeClient:
        with self._lock:
            if self.client is not None:
                # ``close`` stops the owned server; drop the stale client so a
                # later build can start a fresh server instead of using a dead
                # base URL.
                if self.server is not None and self.server.client is None:
                    self.client = None
                else:
                    return self.client
            if self.server is None:
                self.server = OpenCodeServer(cwd=cwd)
            elif cwd is not None and self.server.cwd is None:
                self.server.cwd = cwd
            if cwd is not None and self.server.log_path is None:
                self.server.log_path = Path(cwd).resolve().parent / "logs" / "opencode.log"
            self.client = self.server.start()
            return self.client

    def _require(self, build_id: str) -> BuildSession:
        session = self.sessions.get(build_id)
        if session is None:
            raise KeyError(f"unknown build: {build_id}")
        return session

    def _set_state(
        self,
        session: BuildSession,
        state: str,
        *,
        outcome: str | None = None,
        error: str | None = None,
    ) -> BuildSession:
        session.state = state
        session.updated_at = utc_now()
        if outcome is not None:
            session.outcome = outcome
        if error is not None:
            session.error = error
        session.workspace.update_result(
            state=session.state,
            outcome=session.outcome,
            session_id=session.session_id,
            harness=session.harness,
            model=session.model,
            error=session.error,
            session=session.to_dict(),
        )
        return session

    def _append_adapter_event(
        self,
        session: BuildSession,
        event_type: str,
        **data: Any,
    ) -> HarnessEvent:
        event = HarnessEvent(
            type=event_type,
            source_type="adapter",
            session_id=session.session_id,
            data=data,
            created_at=utc_now(),
        )
        session.workspace.append_event(event)
        return event

    def start_build(self, task: BuildTask) -> BuildSession:
        with self._lock:
            if task.build_id in self.sessions:
                raise HarnessStateError(f"build already exists: {task.build_id}")
            workspace = BuildWorkspace.create(
                self.workspace_root,
                task,
                pause_gate=self.pause_gate,
                dependency_tool=self.dependency_tool,
            )
            client = self._ensure_client(cwd=workspace.work_dir)
            permissions = task.extra.get("permissions")
            if not isinstance(permissions, list):
                permissions = self.permissions
            try:
                created = client.create_session(
                    directory=str(workspace.work_dir),
                    title=_session_title(task),
                    model=task.model or self.model,
                    permissions=permissions,
                )
            except Exception as exc:
                workspace.update_result(
                    state="FINISHED",
                    outcome="failed",
                    error=f"{type(exc).__name__}: {exc}",
                )
                raise
            harness = {
                "name": "opencode",
                "version": getattr(self.server, "version", None),
                "adapter_version": ADAPTER_VERSION,
                "transport": "http+sse",
            }
            session = BuildSession(
                build_id=task.build_id,
                state="CREATED",
                workspace=workspace,
                session_id=str(created["id"]),
                model=task.model or self.model,
                harness=harness,
            )
            self.sessions[task.build_id] = session
            self._append_adapter_event(session, "build_created")
            self._set_state(session, "CREATED")
            return session

    def start_build_from_fork(
        self, task: BuildTask, *, source_session_id: str
    ) -> BuildSession:
        with self._lock:
            if task.build_id in self.sessions:
                raise HarnessStateError(f"build already exists: {task.build_id}")
            workspace = BuildWorkspace.create(
                self.workspace_root,
                task,
                pause_gate=self.pause_gate,
                dependency_tool=self.dependency_tool,
            )
            client = self._ensure_client(cwd=workspace.work_dir)
            permissions = task.extra.get("permissions")
            if not isinstance(permissions, list):
                permissions = self.permissions
            fork_id: str | None = None
            try:
                forked = client.fork_session(source_session_id, before=None)
                fork_id = str(forked["id"])
                client.move_session(
                    fork_id, directory=str(workspace.work_dir)
                )
                inbox = client.inbox(fork_id)
                target = Path(workspace.work_dir).resolve()
                moved = any(
                    item.get("type") == "move"
                    and Path(
                        str(
                            (item.get("payload") or {})
                            .get("location", {})
                            .get("directory", "")
                        )
                    ).resolve()
                    == target
                    for item in inbox
                )
                if not moved:
                    raise HarnessStateError(
                        "fork session move was not queued for the new workspace"
                    )
                model = task.model or self.model
                if model:
                    client.switch_model(fork_id, model)
                client.update_session(
                    fork_id,
                    title=_session_title(task),
                    permissions=permissions,
                )
            except Exception as exc:
                if fork_id:
                    try:
                        client.delete_session(fork_id, timeout=3)
                    except Exception:
                        logger.debug("fork cleanup failed", exc_info=True)
                workspace.update_result(
                    state="FINISHED",
                    outcome="failed",
                    error=f"{type(exc).__name__}: {exc}",
                )
                raise HarnessStateError(
                    f"cannot start build from fork: {type(exc).__name__}: {exc}"
                ) from exc
            harness = {
                "name": "opencode",
                "version": getattr(self.server, "version", None),
                "adapter_version": ADAPTER_VERSION,
                "transport": "http+sse",
                "forked_from": source_session_id,
            }
            session = BuildSession(
                build_id=task.build_id,
                state="CREATED",
                workspace=workspace,
                session_id=fork_id,
                model=task.model or self.model,
                harness=harness,
            )
            self.sessions[task.build_id] = session
            self._append_adapter_event(
                session,
                "build_forked",
                source_session_id=source_session_id,
                fork_session_id=fork_id,
            )
            self._set_state(session, "CREATED")
            return session

    def send_prompt(self, build_id: str, text: str) -> dict[str, Any]:
        with self._lock:
            session = self._require(build_id)
            if session.terminal:
                raise HarnessStateError(
                    f"cannot prompt build {build_id} in state {session.state}"
                )
            if session.workspace.is_paused():
                raise HarnessStateError(f"build {build_id} is paused")
            client = self._ensure_client()
            if session.session_id is None:
                raise HarnessStateError(f"build {build_id} has no session")
            result = client.send_prompt(session.session_id, text)
            self._append_adapter_event(
                session, "prompt_sent", characters=len(text)
            )
            self._set_state(session, "RUNNING")
            return result

    def continue_prompt(self, build_id: str, text: str) -> dict[str, Any]:
        """Prompt a session again after it finished, keeping its conversation."""
        with self._lock:
            session = self._require(build_id)
            # BuildService flips the state to RUNNING before restarting the
            # event pump, so both states are valid at this boundary.
            if session.state not in {"FINISHED", "RUNNING"}:
                raise HarnessStateError(
                    f"cannot continue build {build_id} in state {session.state}"
                )
            if session.workspace.is_paused():
                raise HarnessStateError(f"build {build_id} is paused")
            client = self._ensure_client()
            if session.session_id is None:
                raise HarnessStateError(f"build {build_id} has no session")
            result = client.send_prompt(session.session_id, text)
            session.outcome = None
            session.error = None
            self._append_adapter_event(
                session, "prompt_sent", characters=len(text), repair=True
            )
            self._set_state(session, "RUNNING")
            return result

    def adopt_build(
        self,
        build_id: str,
        *,
        session_id: str,
        workspace: BuildWorkspace,
        model: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> BuildSession:
        """Reload a persisted OpenCode session and mark it interrupted.

        The conversation survives ``opencode serve`` restarts in the local
        OpenCode data directory, so the host can reattach by session id and
        wait for an explicit user continuation.  Stale permission requests
        from the interrupted turn are rejected so that the next prompt is not
        blocked behind a request whose UI is gone.
        """
        with self._lock:
            existing = self.sessions.get(build_id)
            if existing is not None:
                return existing
            client = self._ensure_client(cwd=workspace.work_dir)
            try:
                payload = client.get_session(session_id)
            except OpenCodeHttpError as exc:
                if exc.status == 404:
                    raise HarnessStateError(
                        f"build session is no longer available: {session_id}"
                    ) from exc
                raise
            except Exception as exc:
                raise HarnessStateError(
                    "build session is no longer available: "
                    f"{type(exc).__name__}: {exc}"
                ) from exc
            location = payload.get("location")
            directory = (
                str(location.get("directory") or "")
                if isinstance(location, dict)
                else ""
            )
            if directory and not _same_directory(directory, workspace.work_dir):
                raise HarnessStateError(
                    "persisted session directory does not match the build "
                    f"workspace: {directory}"
                )
            rejected = 0
            try:
                for permission in client.list_permissions(session_id):
                    request_id = permission.get("id")
                    if not request_id:
                        continue
                    try:
                        client.reply_permission(
                            session_id,
                            str(request_id),
                            "reject",
                            message=(
                                "host service restarted; previous permission "
                                "request expired"
                            ),
                        )
                        rejected += 1
                    except Exception:
                        logger.debug(
                            "stale permission cleanup failed for %s",
                            session_id,
                            exc_info=True,
                        )
            except Exception:
                logger.debug(
                    "stale permission list failed for %s",
                    session_id,
                    exc_info=True,
                )
            session = BuildSession(
                build_id=build_id,
                state="FINISHED",
                workspace=workspace,
                session_id=session_id,
                model=model or self.model,
                harness={
                    "name": "opencode",
                    "version": getattr(self.server, "version", None),
                    "adapter_version": ADAPTER_VERSION,
                    "transport": "http+sse",
                    "recovered": True,
                },
                outcome="interrupted",
                error=error or "服务重启，构建会话已中断",
            )
            self.sessions[build_id] = session
            self._append_adapter_event(
                session,
                "build_recovered",
                stale_permissions_rejected=rejected,
            )
            return session

    def detach(self, build_id: str) -> BuildSession:
        """Interrupt the remote turn but keep its conversation for recovery."""
        with self._lock:
            session = self._require(build_id)
            if session.terminal:
                return session
            client = None
            errors: list[str] = []
            try:
                client = self._ensure_client()
            except Exception as exc:  # noqa: BLE001 - detach boundary
                errors.append(f"server: {type(exc).__name__}: {exc}")
            if client is not None and session.session_id is not None:
                try:
                    for permission in client.list_permissions(session.session_id):
                        request_id = permission.get("id")
                        if request_id:
                            try:
                                client.reply_permission(
                                    session.session_id,
                                    str(request_id),
                                    "reject",
                                    message="host service stopped",
                                )
                            except Exception:
                                logger.debug(
                                    "stale permission cleanup failed for %s",
                                    session.session_id,
                                    exc_info=True,
                                )
                except Exception:
                    logger.debug(
                        "stale permission list failed for %s",
                        session.session_id,
                        exc_info=True,
                    )
                try:
                    client.interrupt(session.session_id, resume=False)
                except Exception as exc:  # noqa: BLE001 - detach boundary
                    errors.append(f"interrupt: {type(exc).__name__}: {exc}")
            error = "; ".join(errors) or None
            self._append_adapter_event(
                session,
                "build_interrupted",
                reason="service stopped",
                errors=errors,
            )
            return self._set_state(
                session,
                "FINISHED",
                outcome="interrupted",
                error=error or "服务停止，构建会话已中断",
            )

    def shutdown(self) -> None:
        """Stop the owned server without deleting persisted sessions."""
        with self._lock:
            if self._owns_server and self.server is not None:
                self.server.stop()
                self.client = None

    def stream_events(self, build_id: str) -> Iterator[HarnessEvent]:
        session = self._require(build_id)
        client = self._ensure_client()
        if session.session_id is None:
            raise HarnessStateError(f"build {build_id} has no session")
        tool_names: dict[str, str] = {}
        for raw in client.events(timeout=self.event_timeout):
            event = normalize_event(
                raw,
                capture_reasoning=self.capture_reasoning,
            )
            if event.session_id and event.session_id != session.session_id:
                continue
            call_id = str(event.data.get("call_id") or "")
            if call_id and event.type in {"tool_started", "tool_input"}:
                name = str(event.data.get("tool") or "")
                if name and not name.startswith("call_"):
                    tool_names[call_id] = name
            if event.type == "tool_finished" and call_id:
                name = tool_names.get(call_id) or str(event.data.get("tool") or "")
                if name in {"edit", "patch"} and event.data.get("change") is None:
                    attach_tool_change(
                        client,
                        session.session_id,
                        event,
                        tool_name=name,
                    )
                elif name == "write" and event.data.get("write") is None:
                    attach_tool_write(
                        client,
                        session.session_id,
                        event,
                        tool_name=name,
                    )
                tool_names.pop(call_id, None)
            session.workspace.append_event(event)
            yield event

    def reply_permission(
        self,
        build_id: str,
        request_id: str,
        decision: str,
        *,
        message: str | None = None,
    ) -> None:
        with self._lock:
            session = self._require(build_id)
            if session.session_id is None:
                raise HarnessStateError(f"build {build_id} has no session")
            try:
                self._ensure_client().reply_permission(
                    session.session_id,
                    request_id,
                    decision,
                    message=message,
                )
            except OpenCodeHttpError as exc:
                if exc.status == 404 and exc.code == "PermissionNotFoundError":
                    self._append_adapter_event(
                        session,
                        "permission_already_settled",
                        request_id=request_id,
                    )
                    return
                raise
            self._append_adapter_event(
                session,
                "permission_replied",
                request_id=request_id,
                decision=decision,
            )

    def list_permissions(self, build_id: str) -> list[dict[str, Any]]:
        session = self._require(build_id)
        if session.session_id is None:
            return []
        return self._ensure_client().list_permissions(session.session_id)

    def request_dependency(
        self,
        build_id: str,
        request: dict[str, Any],
        *,
        approved: bool = False,
    ) -> dict[str, Any]:
        session = self._require(build_id)
        if self.dependency_policy is None:
            raise HarnessUnsupportedError(
                "no dependency policy is configured for this adapter"
            )
        decision = self.dependency_policy.request(
            DependencyRequest.from_dict(request),
            approved=approved,
        )
        event_type = {
            "available": "dependency_available",
            "installed": "dependency_installed",
            "failed": "dependency_failed",
            "denied": "dependency_denied",
            "approval_required": "dependency_approval_required",
        }.get(decision.status, "dependency_requested")
        self._append_adapter_event(
            session,
            event_type,
            name=decision.name,
            version=decision.version,
            status=decision.status,
            detail=decision.detail,
        )
        return decision.to_dict()

    def pause(self, build_id: str) -> BuildSession:
        with self._lock:
            session = self._require(build_id)
            if session.terminal:
                return session
            session.workspace.set_paused(True)
            self._append_adapter_event(session, "build_pausing")
            return self._set_state(session, "PAUSING")

    def resume(self, build_id: str) -> BuildSession:
        with self._lock:
            session = self._require(build_id)
            if session.state not in {"PAUSING", "PAUSED"}:
                raise HarnessStateError(
                    f"cannot resume build {build_id} in state {session.state}"
                )
            session.workspace.set_paused(False)
            self._append_adapter_event(session, "build_resumed")
            return self._set_state(session, "RUNNING")

    def cancel(self, build_id: str) -> BuildSession:
        with self._lock:
            session = self._require(build_id)
            if session.terminal:
                return session
            self._set_state(session, "CANCELLING")
            client = self._ensure_client()
            if session.session_id is None:
                return self._set_state(session, "CANCELLED", outcome="cancelled")
            errors: list[str] = []
            try:
                for permission in client.list_permissions(session.session_id):
                    request_id = permission.get("id")
                    if request_id:
                        client.reply_permission(
                            session.session_id,
                            str(request_id),
                            "reject",
                            message="build cancelled",
                        )
            except Exception as exc:  # noqa: BLE001 - cancellation boundary
                errors.append(f"permission cleanup: {type(exc).__name__}: {exc}")
            try:
                client.interrupt(session.session_id, resume=False)
            except Exception as exc:  # noqa: BLE001 - cancellation boundary
                errors.append(f"interrupt: {type(exc).__name__}: {exc}")
            try:
                client.delete_session(session.session_id)
            except Exception as exc:  # noqa: BLE001 - cancellation boundary
                errors.append(f"delete session: {type(exc).__name__}: {exc}")
            error = "; ".join(errors) if errors else None
            self._append_adapter_event(
                session, "build_cancelled", errors=errors
            )
            return self._set_state(
                session,
                "CANCELLED",
                outcome="cancelled",
                error=error,
            )

    def collect_artifacts(self, build_id: str) -> dict[str, str]:
        with self._lock:
            session = self._require(build_id)
            artifacts = session.workspace.artifact_map()
            session.workspace.update_result(artifacts=artifacts)
            return artifacts

    def close(self, build_id: str) -> BuildSession:
        with self._lock:
            session = self._require(build_id)
            if not session.terminal:
                if session.session_id is not None:
                    try:
                        self._ensure_client().delete_session(session.session_id)
                    except Exception as exc:  # noqa: BLE001 - close boundary
                        session.error = f"delete session: {type(exc).__name__}: {exc}"
                self._set_state(session, "FINISHED", outcome=session.outcome or "closed")
            if self._owns_server and self.server is not None:
                self.server.stop()
                self.client = None
            session.workspace.update_result(
                state=session.state,
                outcome=session.outcome,
                artifacts=session.workspace.artifact_map(),
                harness=session.harness,
                session_id=session.session_id,
                error=session.error,
            )
            return session

    def status(self, build_id: str) -> BuildSession:
        return self._require(build_id)

    def usage(self, build_id: str) -> dict[str, Any] | None:
        session = self._require(build_id)
        if not session.session_id:
            return None
        with self._lock:
            client = self.client
        if client is None:
            # Do not start a new server just to read usage after shutdown.
            return None
        info = client.get_session(session.session_id)
        tokens = info.get("tokens")
        tokens = tokens if isinstance(tokens, dict) else {}
        values: dict[str, Any] = {}
        for key in ("input", "output", "reasoning"):
            value = tokens.get(key)
            if type(value) in {int, float}:
                values[key] = int(value)
        cost = info.get("cost")
        if type(cost) in {int, float}:
            values["cost"] = float(cost)
        return values
