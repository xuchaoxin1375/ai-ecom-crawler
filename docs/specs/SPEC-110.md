---
title: 构建工作区站点地图探测工具
spec_id: SPEC-110
document_type: spec
status: verified
owner: OpenCode
design: ../110-构建工作区站点地图探测工具设计.md
updated: 2026-12-21
---

# SPEC-110：构建工作区站点地图探测工具

## 目标

给 `probe.py` 增加 `sitemap` 子命令，让构建 Agent 用一条命令读取 `.xml.gz`、判断 index／urlset、统计 loc 数和截取样例，不再为同类动作临时写解压脚本。

## 非目标

- 不递归抓取 sitemap index 的所有子图。
- 不按规则或站点范围过滤 URL；只用显式 `--pattern` 统计。
- 不抓取商品页，不写任务账本，不改变运行期 worker、规则 schema、API 或界面。
- 不新增 Python 依赖，不支持 `.zip`／`.bz2`／`.7z`。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 sitemap 命令 | OpenCode | `app/src/ecom_crawler/build_tools.py`、`app/tests/test_build_tools.py` | 运行期 fetcher、worker、规则加载器 | 现有 `requests` | `sitemap` 子命令、gzip 有界解压、index／urlset 摘要和失败 JSON 有单测 |
| T-02 工作区提示 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/tests/test_build_check.py`（如需要） | 构建状态、验证和会话语义 | T-01 | 新构建 `work/AGENTS.md` 有 `probe.py sitemap` 示例，并禁止为同类动作临时写解压脚本 |
| T-03 文档与交接 | 协调者 | `docs/110-...`、本 spec、`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md` | 历史验收记录 | T-01～T-02 | 设计、AC、证据和未覆盖项写清；文档检查通过 |

## 验收条件

| 编号 | 级别 | 条件 |
| --- | --- | --- |
| AC-01 | MUST | `probe.py sitemap --url ...` 请求 URL 并输出 `ok`、`status`、`content_type`、`bytes`、`sha256`、`compressed`、`compression`、`xml_bytes`。 |
| AC-02 | MUST | gzip 魔数为 `1f 8b` 时用 `gzip.GzipFile` 有界解压；`.xml.gz` urlset 输出 `sitemap_type=urlset`、`locations` 和最多 `limit` 条样例。 |
| AC-03 | MUST | gzip 或未压缩的 sitemap index 输出 `sitemap_type=index`、`children` 和有限子图样例。 |
| AC-04 | MUST | 损坏／截断 gzip、超过 `--max-xml-bytes`、非 XML 页面和未知根类型返回非零退出码、`ok=false`，并带稳定 `reason`。 |
| AC-05 | MUST | `--pattern` 可重复传入，对完整 `<loc>` URL（含查询参数）匹配，输出匹配数、逐 pattern 计数和匹配样例；样例经 `redact_text()`，截断时 `samples_truncated=true`；输出 URL 语言前缀分布。 |
| AC-06 | MUST | 原始响应超过 `--max-bytes` 或下载／写文件失败时返回结构化错误，不写伪成功摘要。 |
| AC-07 | MUST | 新构建和修复工作区 `work/AGENTS.md` 包含 `sitemap` 入口和禁止临时解压脚本的约束。 |
| AC-08 | MUST | `build` 分组、`ruff`、前端 lint／typecheck／test／format／build、文档链接和导出通过。 |

## 验证

```powershell
python -m uv run --project app --extra dev --frozen python app/tests/run.py build -q
python -m uv run --project app --extra dev --frozen python app/tests/run.py all -q
python -m uv run --project app --extra dev --frozen ruff check app
cd app/frontend
npm run lint
npm run typecheck
npm test
npm run format:check
npm run build
```

真实 sitemap 冒烟：

```powershell
python probe.py sitemap --url https://modellbahn-breiter.de/sitemap.xml --limit 5
```

## 验证记录

- 后端 `build` 171 项（`test_build_tools` 10 项、`test_build_check` 7 项）通过；`all` 838 项（分片 227／186／217／208）和 `ruff` 通过。
- 真实 Modellbahn 冒烟：sitemap index 4 个子图；子图 `.xml.gz` 439,023 字节、解压后 5,698,588 字节、28,070 条 loc；`--pattern /modelleisenbahn/` 匹配 16,170 条。工具输出 `compressed=true`、`compression=gzip`、`sitemap_type=urlset`。
- 工作区 `probe.py --help` 已显示 `sitemap`；`work/AGENTS.md` 增加 sitemap 示例和“不要临时写解压脚本”的约束。
- 前端 82 个测试文件 503 项及 lint／typecheck／format／build 通过；文档 229 个文件 2575 条链接、示例、239 个文件导出复核通过。
- 8765 已重启并加载新代码，`/api/health` 200；未新建真实构建任务。
- 证据在仓库外 `workbench/spec-110-probe-sitemap-20261204/`，包含 index／child 的 JSON 输出和复核 README。
- 未覆盖：递归抓取 sitemap index 的全部子图、hreflang-only sitemap、挑战页和 50 MiB 以上 XML。

## 风险与回滚

- 大 XML 解析仍会占用内存；50 MiB 上限只保证不会先完整解压再判断，不替代流式 XML。
- `requests` 会自动解掉 HTTP `Content-Encoding: gzip`；文件级 gzip 仍由魔数识别，两个概念在输出里分开记录。
- 回滚：删除 `sitemap` 子命令、helper、测试和工作区提示；不迁移账本、规则或运行数据。

## 本地验收复核

2026-12-21，基线 `2000207`，Windows、Python 3.13.13。在现有构建 Python 上通过真实回环 HTTP 复跑 `sitemap`，核对 gzip urlset 和 index、完整 URL 匹配、语言前缀、摘要、输出限额和结构化错误。核对新建与修复工作区的 `AGENTS.md` 说明，`build` 234 项和前端 874 项通过，无跳过。2026-12-04 已保存的 Modellbahn index 和子图原始 JSON 仍可核对。

仓库外复跑日志见 `workbench/spec-followup-acceptance-20261221/`。
