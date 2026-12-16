"""Transport-level proxy endpoint health checks.

After a reboot local mihomo listeners are commonly gone while the task or
build still records ``http://127.0.0.1:17211``.  The gate is deliberately a
short TCP connect: no HTTP request is sent through the proxy, so upstream node
or target-site failures cannot be misreported as "the proxy is not running".
"""

from __future__ import annotations

import errno
import ipaddress
import socket
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

DEFAULT_PROXY_TIMEOUT_SECONDS = 1.5

_SCHEME_PORTS = {
    "http": 80,
    "https": 443,
    "socks5": 1080,
    "socks5h": 1080,
}


class ProxyEndpointError(ValueError):
    """The proxy URL cannot describe a TCP endpoint."""


@dataclass(frozen=True)
class ProxyEndpoint:
    url: str
    host: str
    port: int


def parse_proxy_endpoint(value: str) -> ProxyEndpoint:
    text = str(value or "").strip()
    if not text:
        raise ProxyEndpointError("代理 URL 为空")
    if len(text) > 500:
        raise ProxyEndpointError("代理 URL 不能超过 500 个字符")
    try:
        parsed = urlsplit(text)
    except ValueError as exc:
        raise ProxyEndpointError("代理 URL 格式无效") from exc
    scheme = parsed.scheme.lower()
    if scheme not in _SCHEME_PORTS:
        raise ProxyEndpointError("代理 URL 只支持 http、https 或 socks5")
    if parsed.username or parsed.password:
        raise ProxyEndpointError("代理 URL 不能包含账号或密码")
    if parsed.query or parsed.fragment:
        raise ProxyEndpointError("代理 URL 不能包含查询参数或片段")
    host = parsed.hostname
    if not host:
        raise ProxyEndpointError("代理 URL 缺少主机名")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ProxyEndpointError("代理 URL 端口无效") from exc
    if port is None:
        port = _SCHEME_PORTS[scheme]
    if not 1 <= port <= 65535:
        raise ProxyEndpointError("代理 URL 端口无效")
    return ProxyEndpoint(url=text, host=host, port=port)


def is_loopback_host(host: str) -> bool:
    normalized = str(host or "").strip().lower().strip("[]")
    if not normalized:
        return False
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def _connect_error_text(exc: OSError) -> str:
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "连接超时"
    if isinstance(exc, socket.gaierror):
        return "无法解析主机"
    winerror = getattr(exc, "winerror", None)
    code = exc.errno
    if winerror in {10061, 10049} or code == errno.ECONNREFUSED:
        return "连接被拒绝"
    if winerror == 10060 or code == errno.ETIMEDOUT:
        return "连接超时"
    if winerror in {10051, 10064, 10065} or code in {
        errno.ENETUNREACH,
        errno.EHOSTUNREACH,
    }:
        return "无法到达主机"
    detail = getattr(exc, "strerror", "") or type(exc).__name__
    return f"连接失败：{detail}"


def probe_proxy_tcp(
    value: str,
    *,
    timeout: float = DEFAULT_PROXY_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Return a serialisable reachability result for a proxy URL."""

    raw = str(value or "").strip()
    try:
        endpoint = parse_proxy_endpoint(raw)
    except ProxyEndpointError as exc:
        return {
            "ok": False,
            "url": raw,
            "host": "",
            "port": None,
            "error": str(exc),
            "latency_ms": None,
            "instance": None,
        }
    started = time.monotonic()
    try:
        with socket.create_connection(
            (endpoint.host, endpoint.port),
            timeout=max(0.05, float(timeout)),
        ):
            pass
    except OSError as exc:
        return {
            "ok": False,
            "url": endpoint.url,
            "host": endpoint.host,
            "port": endpoint.port,
            "error": _connect_error_text(exc),
            "latency_ms": None,
            "instance": None,
        }
    latency_ms = max(0, int((time.monotonic() - started) * 1000))
    return {
        "ok": True,
        "url": endpoint.url,
        "host": endpoint.host,
        "port": endpoint.port,
        "error": "",
        "latency_ms": latency_ms,
        "instance": None,
    }
