---
title: 站点地图压缩与浏览器文档读取加固
spec_id: SPEC-109
document_type: spec
status: verified
owner: OpenCode
design: ../109-站点地图压缩与浏览器文档读取加固设计.md
updated: 2026-12-21
---

# SPEC-109：站点地图压缩与浏览器文档读取加固

## 目标

让 gzip sitemap 在 browser 引擎、损坏压缩包和超大正文三个边界上都有确定行为；成功路径、规则 schema、API 字段和界面保持不变。

## 非目标

- 不支持 `.zip`、`.bz2`、`.7z`。
- 不新增 sitemap 上传、手工解压、预览工具或界面入口。
- 不补 `content_encoding` 响应头采集。
- 不改变发现来源、分页、判型、停止条件或 `max_sitemaps` 语义。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 共享文档 URL 判断 | OpenCode | `app/src/ecom_crawler/runtime/fetcher.py`、`app/src/ecom_crawler/runtime/stealth.py` | 静态抓取行为、stealth 挑战流程 | 现有 `urlparse` | `is_document_url()` 对现有后缀返回真；stealth 原行为不回归 |
| T-02 browser 文档读取 | OpenCode | `app/src/ecom_crawler/runtime/browser.py`、`app/tests/test_browser.py` | HTML 渲染、listing advance、挑战处理语义 | T-01 | 无 advance 的文档 URL 走 `page.context.request`，不调用 `page.goto`；HTML 页面仍走渲染 |
| T-03 gzip 错误与大小上限 | OpenCode | `app/src/ecom_crawler/runtime/runner.py`、`app/src/ecom_crawler/runtime/analysis.py`、`app/tests/test_control_flow.py` | 规则 schema、任务状态机、API 结构 | 无 | 截断／损坏 gzip 返回 `sitemap_gzip_error`；超过 50 MiB 返回 `sitemap_too_large`；正常 gzip 不回归 |
| T-04 文档与交接 | 协调者 | `docs/109-...`、本 spec、`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`docs/22-...` | 历史验收记录 | T-01～T-03 | 支持范围、失败原因、验证证据和未覆盖项写清；文档检查通过 |

## 验收条件

| 编号 | 级别 | 条件 |
| --- | --- | --- |
| AC-01 | MUST | `is_document_url()` 在 `fetcher.py` 中提供，stealth 与 browser 共用；现有 stealth gzip 用例通过。 |
| AC-02 | MUST | browser 在无 `advance` 且 URL 为文档后缀时使用上下文 request 读取正文，并返回状态、URL、正文、`content_type` 和引擎元数据；不触发 `page.goto`。 |
| AC-03 | MUST | browser 对 HTML 页面和带 `advance` 的 listing 仍使用 `page.goto`；现有 browser 用例通过。 |
| AC-04 | MUST | 截断或损坏的 gzip 返回 `FAILED`，`reason=sitemap_gzip_error`，`failure_class=permanent`，并保留 `compressed=true`。 |
| AC-05 | MUST | 解压后或未压缩正文超过 `MAX_SITEMAP_XML_BYTES` 时返回 `FAILED`，`reason=sitemap_too_large`，`failure_class=permanent`；正常 gzip urlset／index 不回归。 |
| AC-06 | MUST | `runtime/analysis.py` 提供 `sitemap_too_large` 中文标签；不改变 API 字段和前端类型。 |
| AC-07 | MUST | `runtime`、`browser` 分组和 `ruff` 通过；前端 lint／typecheck／test／format／build 通过；文档链接与导出检查通过。 |

## 验证

```powershell
python -m uv run --project app --extra dev --frozen python app/tests/run.py runtime -q
python -m uv run --project app --extra dev --frozen python app/tests/run.py browser -q
python -m uv run --project app --extra dev --frozen ruff check app
cd app/frontend
npm run lint
npm run typecheck
npm test
npm run format:check
npm run build
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/check_examples.py
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

真实站点复核按 `docs/12-验收基准站点.md` 的 Modellbahn 记录复用，不新增网络请求，除非用户指定站点。

## 验证记录

- 后端 `all` 835 项（分片 243／190／184／218）、`runtime` 131 项、`browser` 26 项和 `ruff` 通过；新增截断 gzip、损坏／超大 gzip、未压缩超限用例。
- `browser` 新增 fake page／context 用例，确认 `.xml.gz` 走上下文 request 且不调用 `page.goto`；现有真实 Chromium HTML／listing 用例无回归。
- 前端 82 个测试文件 503 项及 lint／typecheck／format／build 通过，构建无 500 kB 警告。
- 文档链接 227 个文件 2565 条、示例、导出 237 个文件复核通过。
- 8765 已重启并加载新代码，`/api/health` 200、`/workbench` 200，当前任务数为 0。
- 真实站点 Modellbahn 复核通过（`app run` CLI + 现有实验规则；未在 8765 新建任务）：static 与 browser 各 2 个导航项、30 个有效 URL、0 失败；子图解压后 28,070 条 loc、23,413 个商品候选。browser 子图请求 26,361 ms、439,023 字节，真实走通 `page.context.request` 文档读取；证据在仓库外 `workbench/spec-109-sitemap-gzip-20261204/`。
- 未覆盖：Modellbahn 另外 3 个子图、商品页字段、挑战页、登录和 50 MiB 以上 sitemap。

## 风险与回滚

- 文档 URL 改走上下文 request 后不执行 JavaScript；仅限无 advance 的文档后缀，HTML 页面和 listing 不受影响。
- 50 MiB 上限可能拒绝极端大的合法 sitemap；先记录站点和实际大小，再决定是否改为规则级配置。
- 回滚：恢复 browser 的 `page.goto`、删除共享文档判断、恢复 `gzip.decompress` 与 `OSError` 捕获，移除常量、失败标签和新增测试；不迁移账本或规则。

## 本地验收复核

2026-12-21，基线 `2000207`，Windows、Python 3.13.13。本机 Chromium 通过回环 HTTP 读取 `.xml.gz`，核对原始 gzip 字节、状态、URL、类型与引擎，随后验证 HTML 仍执行 JavaScript。`runtime` 184 项、`browser` 26 项和前端 874 项通过，无跳过。复用 2026-12-04 Modellbahn 的原始任务结果和请求记录，未重新访问站点。

仓库外复跑日志见 `workbench/spec-followup-acceptance-20261221/`。
