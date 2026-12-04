---
title: 构建期 stealth 站点地图探测
document_type: design
status: active
updated: 2026-12-04
---

# 构建期 stealth 站点地图探测

## 背景与证据

`probe.py sitemap` 首版用 static `requests`，适合无挑战站点；遇到 Cloudflare 时返回的是挑战 HTML，构建 Agent 仍要临时写 Scrapling 脚本。运行期已经解决同类问题：`stealth` 引擎首次通过页面导航完成挑战，后续文档 URL 用同一浏览器上下文 request 读取，`.xml.gz` 不会触发下载。相关证据见 [ADR 0021](adr/0021-stealth挑战引擎.md)、[未见站构建试点计划](38-未见站构建试点计划.md) 和 [SPEC-109](specs/SPEC-109.md)。

## 目标

- 给 `probe.py sitemap` 增加 `--engine stealth`，先访问一个 warm URL 完成挑战，再读取 sitemap。
- 支持 `.xml.gz` 的上下文 request 读取、profile 复用和可选有头协助。
- 输出与 static 模式相同的 sitemap 摘要，并注明实际引擎、warm URL 和 profile。
- 失败时返回结构化 `challenge_unresolved`、`gzip_error`、`not_xml` 等原因，不让 Agent 猜。

## 非目标

- 不保存、导出或导入 Cookie／凭据；profile 只在调用方指定的目录内复用。
- 不自动点击验证码、不绕过登录、付费或明确拒绝。
- 不替代运行期 `stealth` 引擎；探针只用于构建期读取和统计。
- 不递归抓取 sitemap index 的所有子图；Agent 对需要的子图再次调用。
- 不新增 Python 依赖；使用构建基线已有的 Scrapling。
- `probe.py` 不内置 `chrome-late`／CDP 晚接入；已知早期接入仍被 Turnstile 挡住、而系统 Edge/Chrome 能打开时，构建期改用 `resilient-browser-fetch` 的 `--engine chrome-late --browser-brand edge`，不重复实现浏览器生命周期。

## 设计

### 命令行

```text
python probe.py sitemap --url <sitemap-url> --engine stealth \
  --warm-url https://example.com/ \
  --profile-dir work/stealth-profile \
  [--headful] [--timeout-ms 240000] [--proxy ...] [--locale de-DE]
```

- 默认 `--engine static`，保持现有行为。
- `--warm-url` 可选；未提供且目标是 `.gz` 时，自动 warm 同源首页。
- `--profile-dir` 默认 `stealth-profile`；探针不删除该目录，便于构建期重复使用。
- `--headful` 只影响 stealth；操作员可在本机完成人工验证。
- `--engine stealth` 不接受 `--header`，避免把 Cookie 或认证头伪装成普通请求。

### 抓取流程

- 启动 `Scrapling StealthySession`，使用 `solve_cloudflare=True`、指定 profile、代理、locale 和 user-agent。
- 若有 warm URL，先 `session.fetch(warm_url)`；标题命中挑战或返回非 2xx/3xx 时返回 `challenge_unresolved`。
- sitemap 是文档 URL（`.xml`、`.xml.gz`、`.json` 等）时，优先使用 `session.context.request.get`，共享 warm 后的 Cookie；`.gz` 不使用页面导航，避免下载。
- 上下文 request 对非 `.gz` 文档失败或返回挑战时，回退一次页面抓取；`.gz` 不回退到导航。
- 关闭会话但不删除 profile。

### 输出

在现有 `sitemap` 输出上增加：

- `engine`：`static` 或 `stealth`。
- `warm_url`、`profile_dir`、`headful`。
- `challenge_suspected`、`warm_status`（有 warm 时）。
- 失败原因新增 `challenge_unresolved` 和 `stealth_unavailable`。

现有 `compressed`、`compression`、`sitemap_type`、`locations`、`children`、`language_prefixes`、`--pattern` 和大小上限语义不变。

### 机制图

```mermaid
flowchart TD
    A["probe.py sitemap --engine stealth"] --> B["启动 StealthySession + profile"]
    B --> C{"有 warm-url 或目标是 .gz?"}
    C -->|是| D["页面导航 warm URL"]
    D --> E{"挑战解除?"}
    E -->|否| F["challenge_unresolved"]
    E -->|是| G["上下文 request 读取 sitemap"]
    C -->|否| G
    G --> H{"返回挑战?"}
    H -->|是，且非 .gz| I["页面抓取回退"]
    H -->|否| J["现有 gzip／XML 摘要"]
    I --> J
    J --> K["关闭会话，保留 profile"]
```

## 失败与回滚

- Scrapling 不可用时返回 `stealth_unavailable`，不回退到 static 静默读取。
- warm 页或 sitemap 仍是挑战时返回 `challenge_unresolved`，并保留 URL、状态和标题。
- profile 目录不删除；是否清理由构建工作区或操作员决定。
- 回滚：删除 `--engine stealth` 分支、Scrapling helper 和测试；static 行为不变。

## 验证

- 单测用 fake session／context 验证 warm 后 context request、`.gz` 不导航、挑战失败和非 `.gz` 回退。
- 真实站点用已知 Cloudflare 站点或现有挑战站做一次有界探测；没有可用站点时记录未覆盖。
- 回归：`build` 分组、`ruff`；不改前端时不构造前端变更，但按交付门跑现有前端校验。
