"""Harness-neutral contracts shared by build orchestration and adapters."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

PauseMode = Literal["tool_boundary", "abort_only", "none"]
PermissionMode = Literal["native_ask", "host_policy", "none"]


@dataclass(frozen=True)
class HarnessCapabilities:
    pause_mode: PauseMode = "none"
    permissions: PermissionMode = "none"
    dependency_requests: bool = False
    continue_session: bool = False
    fork_session: bool = False
    adopt_session: bool = False
    model_discovery: bool = False
    model_probe: bool = False
    session_link: bool = False
    usage: bool = False

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class HarnessDescriptor:
    id: str
    label: str
    version: str | None = None
    capabilities: HarnessCapabilities = field(
        default_factory=HarnessCapabilities
    )

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "label": self.label,
            "version": self.version,
            "capabilities": self.capabilities.to_dict(),
        }


@dataclass(frozen=True)
class SessionRef:
    harness_id: str
    session_id: str
    web_url: str | None = None
