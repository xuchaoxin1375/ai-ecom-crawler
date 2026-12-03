"""Harness provider registry and the OpenCode provider.

Business orchestration imports this module instead of importing concrete
OpenCode adapters or servers.  A provider owns harness-level concerns
(descriptor, capabilities, adapter factory and session links); an adapter owns
one build session.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from .adapter import (
    OPENCODE_DESCRIPTOR,
    HarnessAdapter,
    OpenCodeHttpAdapter,
)
from .contracts import HarnessDescriptor, SessionRef
from .dependencies import DependencyPolicy
from .opencode import (
    OpenCodeServer,
    opencode_session_url,
    opencode_web_base_url,
)


class HarnessProviderError(ValueError):
    """Raised when a configured harness is unknown or cannot be created."""


@dataclass(frozen=True)
class HarnessConfig:
    workspace_root: Path
    model: dict[str, object] | None = None
    permissions: list[dict[str, object]] | None = None
    dependency_policy: DependencyPolicy | None = None
    event_timeout: float | None = None
    capture_reasoning: bool = False
    isolate_env: bool = False
    server_env: dict[str, str] = field(default_factory=dict)


class HarnessProvider(Protocol):
    descriptor: HarnessDescriptor

    def create_adapter(self, config: HarnessConfig) -> HarnessAdapter: ...

    def session_link(self, session: SessionRef) -> str | None: ...


class OpenCodeProvider:
    descriptor = OPENCODE_DESCRIPTOR

    def create_adapter(self, config: HarnessConfig) -> HarnessAdapter:
        server = OpenCodeServer(
            cwd=config.workspace_root,
            inherit_env=not config.isolate_env,
            env=config.server_env,
        )
        return OpenCodeHttpAdapter(
            config.workspace_root,
            server=server,
            model=config.model,
            permissions=config.permissions,
            dependency_policy=config.dependency_policy,
            event_timeout=config.event_timeout,
            capture_reasoning=config.capture_reasoning,
        )

    def session_link(self, session: SessionRef) -> str | None:
        if not session.session_id:
            return None
        base_url = opencode_web_base_url()
        if not base_url:
            return None
        return opencode_session_url(base_url, session.session_id)


PROVIDERS: dict[str, HarnessProvider] = {
    OPENCODE_DESCRIPTOR.id: OpenCodeProvider(),
}


def default_harness_id() -> str:
    return os.environ.get("ECOM_BUILD_HARNESS", "").strip() or "opencode"


def get_harness_provider(harness_id: str | None = None) -> HarnessProvider:
    resolved = (harness_id or default_harness_id()).strip()
    provider = PROVIDERS.get(resolved)
    if provider is None:
        known = ", ".join(sorted(PROVIDERS))
        raise HarnessProviderError(
            f"unknown build harness: {resolved}; registered: {known}"
        )
    return provider


def find_harness_provider(harness_id: str | None) -> HarnessProvider | None:
    return PROVIDERS.get((harness_id or "").strip())


def harness_descriptor(harness_id: str | None) -> HarnessDescriptor:
    resolved = (harness_id or "opencode").strip()
    provider = PROVIDERS.get(resolved)
    if provider is not None:
        return provider.descriptor
    return HarnessDescriptor(id=resolved, label=resolved)
