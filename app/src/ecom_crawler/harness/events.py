"""Compatibility import for the OpenCode event normalizer.

OpenCode event names and their mapping live in :mod:`opencode_events`; the
public build-session vocabulary remains :class:`HarnessEvent` in ``models``.
"""

from __future__ import annotations

from .opencode_events import normalize_event

__all__ = ["normalize_event"]
