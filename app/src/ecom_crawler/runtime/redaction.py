"""Best-effort redaction for logs, traces and diagnostic bundles.

This is a display and export boundary, not a security boundary for arbitrary
binary data.  It removes ANSI escapes, common credential headers and bearer
tokens, and masks values in query parameters whose names look secret-like.
"""

from __future__ import annotations

import re

ANSI_RE = re.compile(r"\x1b(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
SECRET_RE = re.compile(
    r"(?i)(authorization|api[_-]?key|access[_-]?token|password|secret|bearer)"
    r"(\s*[:=]\s*|\s+)"
    r"(?!\*\*\*|Bearer\b)([^\s\"']+)"
)
BEARER_RE = re.compile(r"(?i)\bbearer\s+[^\s\"']+")
SENSITIVE_QUERY_RE = re.compile(
    r"(?i)([?&](?:api[_-]?key|access[_-]?token|auth|key|password|secret|token)=)"
    r"([^&\s\"']+)"
)


def strip_ansi(value: str) -> str:
    """Remove terminal SGR/control sequences from text."""

    return ANSI_RE.sub("", value)


def redact_text(value: object) -> str:
    """Redact common secret shapes and return a string.

    The function intentionally stays conservative: it only masks values that
    follow explicit credential names or look like bearer tokens.  It does not
    attempt to detect every possible secret in page text or command output.
    """

    text = strip_ansi(str(value or ""))
    text = BEARER_RE.sub("Bearer ***", text)
    text = SECRET_RE.sub(
        lambda match: f"{match.group(1)}{match.group(2)}***",
        text,
    )
    return SENSITIVE_QUERY_RE.sub(lambda match: f"{match.group(1)}***", text)
