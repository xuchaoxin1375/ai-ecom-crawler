#!/usr/bin/env python3
"""Validate the engine capability card used by build agents."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REQUIRED_HEADINGS = (
    "## 发现来源",
    "## 推进方式",
    "## 获取引擎",
    "## 提取、校验与输出",
    "## 已知缺口",
    "## 参考",
    "## 变更触发",
)
REQUIRED_REFERENCES = (
    "19-采集规则与任务运行时.md",
    "22-网址发现与分页策略.md",
    "37-构建Agent-Harness集成与使用说明.md",
    "20-构建环境与依赖基线.md",
    "adr/0021-stealth挑战引擎.md",
    "adr/0022-挑战页处理边界.md",
)
REQUIRED_CAPABILITY_TERMS = (
    "entry_links",
    "sitemap",
    "listing",
    "html_index",
    "public_json",
    "shopify_json",
    "adapter",
    "page_param",
    "next_link",
    "load_more",
    "infinite_scroll",
    "http_json",
    "browser",
    "stealth",
)
MAX_BYTES = 8 * 1024
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def parse_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    values: dict[str, str] = {}
    for line in text[3:end].splitlines():
        key, separator, value = line.partition(":")
        if separator and key.strip():
            values[key.strip()] = value.strip().strip("\"'")
    return values


def check_card(path: Path) -> list[str]:
    errors: list[str] = []
    if not path.is_file():
        return [f"能力卡不存在: {path}"]
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES:
        errors.append(f"能力卡超过 {MAX_BYTES} 字节: {len(raw)}")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [f"能力卡不是 UTF-8: {exc}"]
    meta = parse_frontmatter(text)
    version = meta.get("version", "")
    if not version:
        errors.append("frontmatter 缺少 version")
    elif not re.fullmatch(r"[0-9]{4}\.[0-9]{2}\.[0-9]{2}-[0-9]+", version):
        errors.append(f"version 格式应为 YYYY.MM.DD-N: {version!r}")
    if not meta.get("updated"):
        errors.append("frontmatter 缺少 updated")
    for heading in REQUIRED_HEADINGS:
        if heading not in text:
            errors.append(f"缺少章节: {heading}")
    for term in REQUIRED_CAPABILITY_TERMS:
        if term not in text:
            errors.append(f"能力卡缺少能力关键词: {term}")
    reference_start = text.find("## 参考")
    if reference_start >= 0:
        reference_text = text[reference_start:]
        for required in REQUIRED_REFERENCES:
            if required not in reference_text:
                errors.append(f"参考章节缺少: {required}")
        for target in LINK_RE.findall(reference_text):
            if "://" in target or target.startswith("#"):
                continue
            if not (path.parent / target).resolve().is_file():
                errors.append(f"参考链接不存在: {target}")
    if "scrapling-official" not in text:
        errors.append("能力卡没有提到 scrapling-official")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "docs"
        / "engine"
        / "engine-capabilities.md",
    )
    args = parser.parse_args(argv)
    errors = check_card(args.path)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    print(f"OK: {args.path} ({args.path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
