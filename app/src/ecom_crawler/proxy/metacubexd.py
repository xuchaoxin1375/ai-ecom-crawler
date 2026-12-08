"""Install and locate the metacubexd static panel.

mihomo can serve a static UI from ``external-ui``; the app pins one known
metacubexd build, verifies its SHA-256 and installs it under the private
``proxy/metacubexd/<version>/`` directory.  The controller secret never enters
this module's serialized output.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import httpx2
import yaml

from .models import ProxyError, isoformat, utc_now

VERSION = "1.278.1"
SOURCE_URL = (
    "https://github.com/MetaCubeX/metacubexd/releases/download/"
    f"v{VERSION}/compressed-dist.tgz"
)
SHA256 = "c99b71a5bf48898d14ed7fdb71866938abe66cb4b7950e18e3162557a1b40c53"
# Domestic networks use verified read-only mirrors first; the original release
# is the fallback.  Every source is checked against the same SHA-256.
MIRROR_PREFIXES = (
    "https://gh-proxy.com/",
    "https://ghfast.top/",
)
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024
MAX_EXTRACTED_BYTES = 64 * 1024 * 1024
MAX_FILES = 500
INSTALL_DIRNAME = "metacubexd"
INSTANCE_UI_DIRNAME = "metacubexd-ui"
METADATA_FILENAME = "metacubexd.json"
LICENSE_FILENAME = "LICENSE"
PANEL_PATH = "/ui/"
EXTERNAL_UI_REFERENCE = f"./{INSTANCE_UI_DIRNAME}"

LICENSE_TEXT = """MIT License Copyright (c) 2023 MetaCubeX

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice (including the next paragraph) shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""


@dataclass(frozen=True)
class MetacubexdInstall:
    version: str
    path: Path
    sha256: str
    source_url: str
    installed_at: str
    file_count: int


def _version_key(value: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", value)
    return tuple(int(part) for part in parts) or (0,)


def _download(url: str) -> bytes:
    try:
        with httpx2.Client(
            follow_redirects=True,
            timeout=httpx2.Timeout(90.0, connect=15.0),
        ) as client, client.stream("GET", url) as response:
            response.raise_for_status()
            chunks: list[bytes] = []
            total = 0
            for chunk in response.iter_bytes():
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise ProxyError(
                        "METACUBEXD_INSTALL_FAILED",
                        f"metacubexd 安装包超过 {MAX_DOWNLOAD_BYTES // 1024 // 1024} MiB",
                        502,
                    )
                chunks.append(chunk)
            return b"".join(chunks)
    except ProxyError:
        raise
    except httpx2.HTTPError as exc:
        raise ProxyError(
            "METACUBEXD_DOWNLOAD_FAILED",
            f"下载 metacubexd 失败：{type(exc).__name__}",
            502,
        ) from exc


def _safe_name(info: tarfile.TarInfo) -> PurePosixPath:
    name = info.name.replace("\\", "/")
    name = name.removeprefix("./")
    path = PurePosixPath(name)
    if (
        not name
        or path.is_absolute()
        or ".." in path.parts
        or re.match(r"^[A-Za-z]:", name)
    ):
        raise ProxyError(
            "METACUBEXD_INSTALL_FAILED",
            f"安装包包含不安全路径：{info.name}",
            502,
        )
    if info.issym() or info.islnk() or info.isdev() or info.isfifo():
        raise ProxyError(
            "METACUBEXD_INSTALL_FAILED",
            f"安装包包含不支持的条目：{info.name}",
            502,
        )
    if not info.isfile() and not info.isdir():
        raise ProxyError(
            "METACUBEXD_INSTALL_FAILED",
            f"安装包包含未知条目：{info.name}",
            502,
        )
    return path


def _extract_tarball(payload: bytes, destination: Path) -> int:
    files = 0
    extracted = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
            for info in archive:
                path = _safe_name(info)
                if info.isdir():
                    continue
                files += 1
                extracted += int(info.size)
                if files > MAX_FILES:
                    raise ProxyError(
                        "METACUBEXD_INSTALL_FAILED",
                        f"安装包文件数超过 {MAX_FILES}",
                        502,
                    )
                if extracted > MAX_EXTRACTED_BYTES:
                    raise ProxyError(
                        "METACUBEXD_INSTALL_FAILED",
                        "metacubexd 解压后体积超过限制",
                        502,
                    )
                target = destination / Path(*path.parts)
                resolved = target.resolve()
                if not resolved.is_relative_to(destination.resolve()):
                    raise ProxyError(
                        "METACUBEXD_INSTALL_FAILED",
                        f"安装包路径越界：{info.name}",
                        502,
                    )
                resolved.parent.mkdir(parents=True, exist_ok=True)
                source = archive.extractfile(info)
                if source is None:
                    raise ProxyError(
                        "METACUBEXD_INSTALL_FAILED",
                        f"无法读取安装包条目：{info.name}",
                        502,
                    )
                with source, resolved.open("wb") as handle:
                    shutil.copyfileobj(source, handle)
    except (tarfile.TarError, OSError) as exc:
        raise ProxyError(
            "METACUBEXD_INSTALL_FAILED",
            f"解压 metacubexd 失败：{type(exc).__name__}",
            502,
        ) from exc
    return files


class MetacubexdManager:
    """Pinned metacubexd installs under ``<proxy dir>/metacubexd``."""

    def __init__(
        self,
        proxy_dir: Path | str,
        *,
        downloader: Callable[[str], bytes] | None = None,
    ) -> None:
        self.root = Path(proxy_dir) / INSTALL_DIRNAME
        self._downloader = downloader or _download
        self._lock = threading.Lock()

    def _read_metadata(self, path: Path) -> dict[str, Any]:
        candidate = path / METADATA_FILENAME
        if not candidate.is_file():
            return {}
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _installations(self) -> list[MetacubexdInstall]:
        if not self.root.is_dir():
            return []
        installs: list[MetacubexdInstall] = []
        for child in self.root.iterdir():
            if not child.is_dir() or not (child / "index.html").is_file():
                continue
            metadata = self._read_metadata(child)
            version = str(metadata.get("version") or child.name)
            installs.append(
                MetacubexdInstall(
                    version=version,
                    path=child,
                    sha256=str(metadata.get("sha256") or ""),
                    source_url=str(metadata.get("source_url") or ""),
                    installed_at=str(metadata.get("installed_at") or ""),
                    file_count=int(metadata.get("file_count") or 0),
                )
            )
        installs.sort(key=lambda item: _version_key(item.version))
        return installs

    def current(self) -> MetacubexdInstall | None:
        installs = self._installations()
        return installs[-1] if installs else None

    def status(self) -> dict[str, Any]:
        installs = self._installations()
        current = installs[-1] if installs else None
        versions = [
            {
                "version": item.version,
                "directory": item.path.as_posix(),
                "installed_at": item.installed_at,
                "current": current is not None and item.path == current.path,
            }
            for item in reversed(installs)
        ]
        return {
            "installed": current is not None,
            "version": current.version if current else VERSION,
            "available_version": VERSION,
            "update_available": bool(current and current.version != VERSION),
            "sha256": current.sha256 if current else SHA256,
            "source_url": current.source_url if current else SOURCE_URL,
            "installed_at": current.installed_at if current else "",
            "file_count": current.file_count if current else 0,
            "directory": current.path.as_posix() if current else "",
            "shared_dir": current.path.as_posix() if current else "",
            "external_ui_reference": EXTERNAL_UI_REFERENCE if current else "",
            "license_present": bool(
                current and (current.path / LICENSE_FILENAME).is_file()
            ),
            "versions": versions,
        }

    def install(self, *, force: bool = False) -> dict[str, Any]:
        with self._lock:
            current = self.current()
            if current is not None and current.version == VERSION and not force:
                result = self.status()
                result["already_installed"] = True
                return result

            payload, source_url, attempts = self._download_verified()
            self.root.mkdir(parents=True, exist_ok=True)
            staging = Path(
                tempfile.mkdtemp(prefix=".staging-", dir=str(self.root))
            )
            target = self.root / VERSION
            backup: Path | None = None
            try:
                file_count = _extract_tarball(payload, staging)
                if not (staging / "index.html").is_file():
                    raise ProxyError(
                        "METACUBEXD_INSTALL_FAILED",
                        "metacubexd 安装包缺少 index.html",
                        502,
                    )
                for extra, text in (
                    (LICENSE_FILENAME, LICENSE_TEXT),
                    (
                        "config.js",
                        (
                            "window.__METACUBEXD_CONFIG__ = {\n"
                            "  defaultBackendURL: window.location.origin,\n"
                            "  githubToken: '',\n"
                            "}\n"
                        ),
                    ),
                    (
                        METADATA_FILENAME,
                        json.dumps(
                            {
                                "version": VERSION,
                                "sha256": SHA256,
                                "source_url": source_url,
                                "installed_at": isoformat(utc_now()),
                                "file_count": file_count,
                            },
                            ensure_ascii=False,
                            indent=2,
                        )
                        + "\n",
                    ),
                ):
                    path = staging / extra
                    if not path.exists() or extra == "config.js":
                        path.write_text(text, encoding="utf-8")
                if target.exists():
                    backup = self.root / f".old-{VERSION}-{os.getpid()}"
                    if backup.exists():
                        shutil.rmtree(backup, ignore_errors=True)
                    target.replace(backup)
                staging.replace(target)
                if backup is not None:
                    shutil.rmtree(backup, ignore_errors=True)
            except ProxyError:
                self._cleanup(staging, backup)
                raise
            except OSError as exc:
                self._cleanup(staging, backup)
                raise ProxyError(
                    "METACUBEXD_INSTALL_FAILED",
                    f"安装 metacubexd 失败：{type(exc).__name__}",
                    502,
                ) from exc

            result = self.status()
            result["already_installed"] = False
            result["installed_now"] = True
            result["source_url"] = source_url
            result["attempts"] = attempts
            return result

    def _download_verified(self) -> tuple[bytes, str, list[dict[str, str]]]:
        attempts: list[dict[str, str]] = []
        candidates = [f"{prefix}{SOURCE_URL}" for prefix in MIRROR_PREFIXES]
        candidates.append(SOURCE_URL)
        for url in candidates:
            try:
                payload = self._downloader(url)
            except ProxyError as exc:
                attempts.append({"url": url, "result": exc.code})
                continue
            digest = hashlib.sha256(payload).hexdigest()
            if digest != SHA256:
                attempts.append({"url": url, "result": "checksum_mismatch"})
                continue
            attempts.append({"url": url, "result": "ok"})
            return payload, url, attempts
        raise ProxyError(
            "METACUBEXD_DOWNLOAD_FAILED",
            "所有 metacubexd 下载来源均不可用或校验失败",
            502,
        )

    @staticmethod
    def _cleanup(staging: Path, backup: Path | None) -> None:
        shutil.rmtree(staging, ignore_errors=True)
        if backup is not None and backup.exists():
            # A failed replacement must leave the previously installed version
            # in place.
            target = staging.parent / VERSION
            if not target.exists():
                backup.replace(target)

    def link_for_home(self, home: str | Path) -> dict[str, Any]:
        """Expose the shared install inside the instance home.

        mihomo only accepts ``external-ui`` under its ``-d`` home (or
        ``SAFE_PATHS``), and the app does not modify instance startup args.
        A directory link named ``metacubexd-ui`` keeps the generated config
        relative and lets several instances share one pinned install.
        """

        current = self.current()
        if current is None:
            raise ProxyError(
                "METACUBEXD_NOT_INSTALLED",
                "还没有安装 metacubexd",
                409,
            )
        home_path = Path(home)
        if not home_path.is_dir():
            raise ProxyError(
                "METACUBEXD_LINK_FAILED",
                f"实例运行目录不存在：{home_path}",
                409,
            )
        link = home_path / INSTANCE_UI_DIRNAME
        target = current.path.resolve()
        if link.exists() or link.is_symlink():
            try:
                if link.resolve() == target:
                    return {
                        "created": False,
                        "path": link.as_posix(),
                        "target": target.as_posix(),
                    }
            except OSError:
                pass
            raise ProxyError(
                "METACUBEXD_LINK_CONFLICT",
                f"{link.name} 已存在且不是当前版本的链接；请手动处理后再试",
                409,
            )
        try:
            if os.name == "nt":
                completed = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link), str(target)],
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=20,
                )
                if completed.returncode != 0:
                    raise OSError(
                        (completed.stderr or completed.stdout or "").strip()
                    )
            else:
                link.symlink_to(target, target_is_directory=True)
        except OSError as exc:
            raise ProxyError(
                "METACUBEXD_LINK_FAILED",
                f"无法在实例目录创建面板链接：{type(exc).__name__}",
                502,
            ) from exc
        return {
            "created": True,
            "path": link.as_posix(),
            "target": target.as_posix(),
        }


def read_external_ui(config_path: str | Path) -> str:
    """Return the configured ``external-ui`` directory, if any."""

    path = Path(config_path)
    if not path.is_file():
        return ""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return ""
    if not isinstance(data, Mapping):
        return ""
    value = data.get("external-ui")
    return str(value or "").strip()


def panel_url(controller: str) -> str:
    text = str(controller or "").strip().rstrip("/")
    if not text:
        return ""
    if not text.startswith(("http://", "https://")):
        text = f"http://{text}"
    return f"{text}{PANEL_PATH}"


def probe_panel(
    controller: str,
    secret: str = "",
    *,
    timeout: float = 2.0,
) -> dict[str, Any]:
    """Check whether the controller serves the metacubexd shell at ``/ui/``."""

    url = panel_url(controller)
    headers = {"Accept": "text/html"}
    if secret:
        headers["Authorization"] = f"Bearer {secret}"
    started = utc_now()
    try:
        with httpx2.Client(
            follow_redirects=True,
            trust_env=False,
            timeout=httpx2.Timeout(timeout, connect=min(timeout, 1.0)),
            headers=headers,
        ) as client:
            response = client.get(url)
    except httpx2.HTTPError as exc:
        return {
            "available": False,
            "reason": "METACUBEXD_PANEL_UNREACHABLE",
            "http_status": None,
            "elapsed_ms": 0,
            "panel_url": url,
            "message": f"面板不可达：{type(exc).__name__}",
        }
    elapsed = int((utc_now() - started).total_seconds() * 1000)
    content_type = response.headers.get("content-type", "")
    body = response.text[:4096] if response.status_code == 200 else ""
    available = response.status_code == 200 and (
        "text/html" in content_type.lower() or "__NUXT__" in body
    )
    reason = ""
    if not available:
        if response.status_code in {401, 403}:
            reason = "METACUBEXD_PANEL_UNAUTHORIZED"
        elif response.status_code == 404:
            reason = "METACUBEXD_EXTERNAL_UI_MISSING"
        else:
            reason = "METACUBEXD_PANEL_UNAVAILABLE"
    return {
        "available": available,
        "reason": reason,
        "http_status": response.status_code,
        "elapsed_ms": elapsed,
        "panel_url": url,
        "message": "" if available else f"控制口 /ui/ 返回 {response.status_code}",
    }
