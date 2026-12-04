---
title: 构建期 stealth 站点地图探测
spec_id: SPEC-111
document_type: spec
status: verified
owner: OpenCode
design: ../111-构建期stealth站点地图探测设计.md
updated: 2026-12-04
---

# SPEC-111：构建期 stealth 站点地图探测

## 目标

让 `probe.py sitemap` 在 Cloudflare 类挑战下先通过 warm URL 建立会话，再用同一上下文读取 sitemap，覆盖 `.xml.gz` 和 profile 复用；static 模式保持不变。

## 非目标

- 不保存、导出或导入 Cookie／凭据。
- 不自动点击验证码、不绕过登录、付费或明确拒绝。
- 不替代运行期 `stealth` 引擎，不递归抓取 sitemap index 全部子图。
- 不新增 Python 依赖，不改变规则 schema、API、界面或运行期 worker。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 stealth 探测 | OpenCode | `app/src/ecom_crawler/build_tools.py`、`app/tests/test_build_tools.py` | 运行期 fetcher、worker、规则加载器 | 构建基线 Scrapling | `--engine stealth`、warm URL、上下文 request、`.gz` 下载规避和失败 JSON 有单测 |
| T-02 工作区提示 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/tests/test_build_check.py`（如需要） | 构建状态、验证和会话语义 | T-01 | 新构建 `work/AGENTS.md` 有 stealth sitemap 示例和 profile 约束 |
| T-03 文档与交接 | 协调者 | `docs/111-...`、本 spec、`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md` | 历史验收记录 | T-01～T-02 | 设计、AC、证据和未覆盖项写清；文档检查通过 |

## 验收条件

| 编号 | 级别 | 条件 |
| --- | --- | --- |
| AC-01 | MUST | `probe.py sitemap --engine stealth` 使用 Scrapling `StealthySession`；输出 `engine=stealth`、`warm_url`、`profile_dir`、`headful`。 |
| AC-02 | MUST | 提供 `--warm-url` 时先抓 warm URL；未提供且目标为 `.gz` 时自动 warm 同源首页；warm 后 sitemap 使用 `session.context.request`。 |
| AC-03 | MUST | `.xml.gz` 在 stealth 下不调用页面导航读取正文；上下文 request 返回 gzip 字节后继续现有解压和摘要。 |
| AC-04 | MUST | warm 页或 sitemap 仍是挑战时返回非零、`ok=false`、`reason=challenge_unresolved`，包含状态和标题；Scrapling 不可用时返回 `stealth_unavailable`。 |
| AC-05 | MUST | 非 `.gz` 文档的上下文 request 挑战或失败时允许一次页面回退；`.gz` 不回退到页面导航。 |
| AC-06 | MUST | `--engine stealth` 不接受 `--header`；profile 目录不删除；static 模式现有行为和测试不回归。 |
| AC-07 | MUST | 工作区 `work/AGENTS.md` 有 stealth sitemap 命令示例，说明 `work/stealth-profile` 复用与不保存凭据。 |
| AC-08 | MUST | `build` 分组、`all`、`ruff`、前端 lint／typecheck／test／format／build、文档链接和导出通过。 |

## 验证

```powershell
python -m uv run --project app --extra dev --frozen python app/tests/run.py build -k build_tools -q
python -m uv run --project app --extra dev --frozen python app/tests/run.py all -q
python -m uv run --project app --extra dev --frozen ruff check app
cd app/frontend
npm run lint
npm run typecheck
npm test
npm run format:check
npm run build
```

真实站点（有可用 CF 站点时）：

```powershell
python probe.py sitemap --url <sitemap-url> --engine stealth \
  --warm-url <entry-url> --profile-dir work/stealth-profile --timeout-ms 240000
```

## 验证记录

- 后端 `build` 174 项（`test_build_tools` 13 项、`test_build_check` 7 项）通过；`all` 841 项（分片 220／184／231／206）和 `ruff` 通过。
- 单测覆盖：warm 后 context request、`.xml.gz` 不调用页面导航、warm 挑战返回 `challenge_unresolved`、`--header` 被拒、Scrapling 缺失返回 `stealth_unavailable`、非 `.gz` 上下文失败后页面回退。
- 本地真实 Scrapling 复核：`--engine stealth --warm-url http://127.0.0.1:<port>/` 读取 gzip 子图，`warm_status=200`、118 字节压缩、157 字节 XML、2 条 loc，退出码 0；证据在仓库外 `workbench/spec-111-stealth-sitemap-20261204/`。
- 真实 Cloudflare 尝试（2026-12-04，`partsfornissans.com`）：直连和本机 7897 代理下，构建探针的 `StealthySession` 在 Turnstile managed 阶段循环约 13／3 分钟未通过，人工终止；未发出 sitemap 请求。
- 同日用系统 Edge（`chrome-late`，独立临时 profile）+ 同一 7897 出口：首页 10.1 秒、161,709 字节；sitemap 62.9 秒、19,008 字节、21 个 loc（16 个 `products-2026-*` 子图）。`htmlmini` + crawl-base Scrapling + 同代理也取得真实首页标题。结论：站点本身可用，失败集中在探针的 Scrapling 早期接入会话／指纹，不能判站点不可用。证据在仓库外 `workbench/spec-111-stealth-cf-20261204-214707/`。
- 工作区 `probe.py --help` 和 `work/AGENTS.md` 已加入 stealth sitemap 示例；profile 保持复用，不保存或导入 Cookie／凭据。
- 前端 82 个测试文件 503 项及 lint／typecheck／format／build 通过；文档链接、示例和导出复核通过。
- 未覆盖／未通过：构建探针在早期接入会话下的真实 CF 通过率、冷启动耗时、操作员有头点击和跨任务凭据复用。探针不内置 `chrome-late`；已知同类站点改用 `resilient-browser-fetch --engine chrome-late --browser-brand edge`。
- 2026-12-04 项目方确认：保持该回退路径并收口；不再把 `chrome-late` 浏览器生命周期复制进 `probe.py`。`partsfornissans.com` 的站点本身已由系统 Edge 和 htmlmini + Scrapling 在同一代理下确认可用；不能据此判断所有 CF 站点不可用，也不能把探针失败写成站点不可采。

## 风险与回滚

- Cloudflare 通过率和冷启动耗时受出口、profile 和 Scrapling 版本影响；探针不承诺一次通过。
- 有头模式需要本机桌面和操作员；无人值守仍以自动求解为准。
- 回滚：删除 `--engine stealth` 分支、Scrapling helper 和测试，保留 static `sitemap` 命令。
