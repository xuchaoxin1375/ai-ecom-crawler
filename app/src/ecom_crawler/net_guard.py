"""Shared guard for user-supplied outbound HTTP(S) targets.

The image proxy and the original-page preview both accept URLs from the UI and
fetch them from the server.  Keeping the protocol, credential, port and public
address checks in one place makes sure both endpoints reject the same private
targets and stay usable if one of them grows another caller.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit


class PublicUrlError(ValueError):
    """The target URL is not an allowed public HTTP(S) URL."""


def _address_is_public(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return bool(address.is_global)


def hostname_is_public(hostname: str, *, subject: str = "URL") -> bool:
    host = hostname.strip().strip("[]").rstrip(".")
    if not host:
        raise PublicUrlError(f"{subject} 缺少主机名")
    lowered = host.lower()
    if lowered == "localhost" or lowered.endswith((".localhost", ".local", ".internal")):
        raise PublicUrlError(f"{subject} 不是公网地址")
    try:
        addresses = {
            item[4][0]
            for item in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        }
    except OSError as exc:
        raise PublicUrlError(f"无法解析{subject}域名") from exc
    if not addresses or not all(_address_is_public(item) for item in addresses):
        raise PublicUrlError(f"{subject} 不是公网地址")
    return True


def validate_public_http_url(
    value: str,
    *,
    subject: str = "URL",
    max_length: int = 2048,
    allow_query: bool = True,
) -> str:
    """Validate a public HTTP(S) URL without accepting embedded credentials."""

    text = str(value or "").strip()
    if not text:
        raise PublicUrlError(f"{subject} 不能为空")
    if len(text) > max_length:
        raise PublicUrlError(f"{subject} 过长")
    parsed = urlsplit(text)
    if parsed.scheme not in {"http", "https"}:
        raise PublicUrlError(f"{subject} 只支持 http 或 https")
    if not parsed.hostname:
        raise PublicUrlError(f"{subject} 缺少主机名")
    if parsed.username or parsed.password:
        raise PublicUrlError(f"{subject} 不能包含账号或密码")
    if not allow_query and parsed.query:
        raise PublicUrlError(f"{subject} 不能包含查询参数")
    try:
        port = parsed.port
    except ValueError as exc:
        raise PublicUrlError(f"{subject} 端口无效") from exc
    if port is not None and not 1 <= port <= 65535:
        raise PublicUrlError(f"{subject} 端口无效")
    hostname_is_public(parsed.hostname, subject=subject)
    return text
