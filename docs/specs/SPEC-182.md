---
title: 构建期接口候选探针与选路证据
spec_id: SPEC-182
document_type: spec
status: implemented
owner: OpenCode
design: ../143-构建期接口候选探针设计.md
updated: 2026-12-28
---

# SPEC-182 构建期接口候选探针与选路证据

构建 Agent 遇到应用壳、字段或翻页缺失、浏览器渲染成本高时，需要先核对公开数据路径，而不是直接切浏览器或逆向站点接口。[接口发现与反爬诊断扩展计划](../142-接口发现与反爬诊断扩展计划.md)把这件事列为近期先做项；本切片在既有 `work/probe.py` 增加只读 `sources` 子命令，输出离线证据、可选有界公开 GET 校验和选路结论。它不改变运行期规则、执行器、任务账本、工作台或导出，不自动生成规则，也不推进暂缓的通用人工采集、POST／GraphQL 或会话表单。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 独立探针模块 | OpenCode | IMPLEMENTED | `app/src/ecom_crawler/build_source_probe.py`（新）、`app/tests/test_build_source_probe.py`（新）、`app/tests/run.py`（仅加入测试分组） |
| T2 子命令接线 | OpenCode | IMPLEMENTED | `app/src/ecom_crawler/build_tools.py`、`app/tests/test_build_tools.py`（未改行为）、`app/tests/test_build_check.py` |
| T3 构建工作区指导 | OpenCode | IMPLEMENTED | `app/src/ecom_crawler/builds.py`、`app/tests/test_builds.py` |
| T4 文档与索引 | OpenCode | IMPLEMENTED | `docs/143-构建期接口候选探针设计.md`（新）、`docs/142-接口发现与反爬诊断扩展计划.md`、`docs/108-构建工作区常用动作与时间线即时高亮设计.md`、`docs/37-构建Agent-Harness集成与使用说明.md`、`docs/19-采集规则与任务运行时.md`、`docs/22-网址发现与分页策略.md`、`docs/engine/engine-capabilities.md`、`docs/README.md`、`docs/specs/README.md`、`docs/15-交接.md`、本页 |

不在范围：运行期 `public_json`／`embedded_json` schema 或执行逻辑；POST／GraphQL／会话 HTTP／动态令牌／签名逆向；下载或逆向整包外链脚本；Cookie、登录态、自定义认证头或验证码求解；自动写入 `rule.yaml`；真实站点探测与模型调用。

## 设计说明与机制图

以[构建期接口候选探针设计](../143-构建期接口候选探针设计.md)为准。关键点：

- 离线用 `lxml.html` 扫描保存 HTML，输出文档线索、JSON-LD、严格 JSON 内嵌脚本（选择器／索引／商品对象路径／列表路径／分页线索）、内联脚本与 `data-*` 的端点候选、表单隐藏字段名和密码字段；不输出脚本原文、响应正文或隐藏值。
- `--probe` 使用与运行期 `static`／`http_json` 同族的 `FetcherSession(impersonate="chrome", retries=0, proxy=...)`，每个候选新建会话、单次公开 GET、无重试、无 Cookie、无自定义认证头；只探测已解析、非模板、无动态查询令牌、同源提取或显式传入的 GET 候选，最多 `--max-probes`（默认 3、上限 5）。
- 探测结果区分 JSON、HTML 回退、非法／超大／非 JSON、认证、需要请求头或会话、挑战、429、HTTP／传输错误；输出脱敏 URL 与耗时、字节数、`items_path`／`url_field`／兼容运行期的 `pagination` 提示。
- 选路结论区分 `use_existing_source`、`use_browser`、`use_adapter`、`stop`，以及未探测时的中间态 `probe_needed`；不构成规则生成或运行时能力声明。
- 本地 HTTP 冒烟只用于验证真实 `FetcherSession` 与本机夹具链路，不代表真实站点验收。

```mermaid
sequenceDiagram
    participant B as 构建 Agent
    participant P as probe.py sources
    participant L as lxml 离线解析
    participant F as FetcherSession
    participant R as 证据 JSON

    B->>P: --html samples/<slug>.html [--url] [--probe]
    P->>L: 扫描文档/JSON-LD/内嵌 JSON/端点/表单
    L-->>P: document + signals + candidates
    alt 指定 --probe 且有可探测 GET 候选
        loop 预算内每个候选
            P->>F: 新建会话，单次只读 GET（无 Cookie／自定义头）
            F-->>P: 状态／内容类型／响应体
            P->>P: JSON 结构分析、分页推断、访问分类
        end
    end
    P->>P: 按证据选择 action/source/reason
    P-->>R: 报告（脱敏）并可选 --out 落盘
    R-->>B: 供 build-notes 与后续规则/渲染决策使用
```

## 验收条件

- **AC-01 离线证据与边界（MUST）**：`probe.py sources --html ...` 默认不发请求，输出 `document`、`signals`（JSON-LD、严格内嵌 JSON 的 `selector`／`index`／商品对象路径与字段提示、非法／超大／赋值包装线索、表单字段名与动态令牌、内联脚本与 `data-*` 候选）、`candidates`、`warnings` 和 `recommendation`；能识别 HTML 有内容、应用壳、JSON-LD 商品、内嵌商品对象与列表；页面 URL 按 `--url`、`<slug>.url`、`canonical`、`og:url` 顺序解析；不输出脚本原文、隐藏字段值、Cookie 或凭据，敏感查询参数脱敏。
- **AC-02 有界公开 GET 校验（MUST）**：只有 `--probe` 才发起请求；逐候选新建 `FetcherSession` 并设置 `impersonate="chrome"`、`retries=0`、可选 `proxy`，单次 GET、无重试、无 Cookie／认证头；只探测已解析、非模板、非动态查询令牌的 GET 候选，跨域、表单、POST 等候选默认不可探测，显式 `--candidate-url` 可加入并仍受同一规则与数量上限约束；记录状态、内容类型、字节数、耗时、结果／访问分类、JSON 列表路径与 `items_path`／`url_field`／`pagination` 提示，覆盖 page／offset／cursor；响应超过 `--max-bytes` 或解析失败不伪造成功。
- **AC-03 选路结论完整且安全（MUST）**：公开 JSON 列表可用给出 `use_existing_source` + `public_json`；内嵌商品对象给出 `embedded_json`，内嵌商品列表但发现侧不支持给出 `use_browser`；JSON-LD／静态内容、未探测候选（`probe_needed`）、401／登录（`stop`）、挑战（`use_browser`）、429（`stop`）、403 需头或会话（`use_adapter`）、其他 HTTP／传输／非 JSON 失败按应用壳或 `stop` 判定、密码表单（`stop`）、POST／动态表单（`use_adapter`）、挑战保存页与纯应用壳（`use_browser`）、无可用数据（`stop`）各有确定结论与理由代码；认证／私有／动态令牌接口不会被建议为 `public_json` 默认来源；探针不写规则文件。
- **AC-04 构建指导与文档（MUST）**：新构建、修复和重写工作区的 `work/AGENTS.md` 与 brief 工作区工具行包含 `probe.py sources` 入口、`--probe --max-probes 3 --proxy` 用法、结论消费方式与禁止项；`probe.py --help` 列出 `sources`；文档同步 `143`、`142`、`108`、`37`、`19`、`22`、引擎能力卡、README 索引、规格索引与交接页，说明不改变运行期契约。
- **AC-05 验证与兼容（MUST）**：合成夹具测试覆盖 AC-01～AC-03 全部场景、预算上限、脱敏、伴随 URL／canonical、非法输入与依赖／传输错误；构建测试分组、测试运行器分组、`ruff`、文档链接、示例和导出检查通过；旧 `fetch`／`sitemap`／`inspect`／`attributes`／`capture` 行为不变。

## 验证方式与证据

- 测试：`app/tests/test_build_source_probe.py` 使用本地临时 HTML、假 `FetcherSession` 与合成 JSON／HTML 响应覆盖离线证据、探针参数、分类和脱敏；`test_builds.py` 与 `test_build_check.py` 检查工作区指导与 `probe.py --help`。
- 后端执行：`python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q`、`... run.py runner -q`、`ruff check app`。
- 本机冒烟：临时本地 `ThreadingHTTPServer` 提供保存页与公开 JSON 夹具，用真实 `FetcherSession` 走 `sources --probe`，验证 JSON 报告与 `--out`；不访问真实站点、不调用模型。
- 文档执行：`python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、`python scripts/export_docs.py`、`python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip`。

## 验证记录

2026-12-28，Windows，Python 3.13，未访问真实站点、未调用模型。实现落点：新增 `app/src/ecom_crawler/build_source_probe.py` 与 `app/tests/test_build_source_probe.py`，`build_tools.py` 注册 `sources` 子命令，`builds.py` 更新工作区工具指导与 prompt 工具行，`app/tests/run.py` 将新测试模块加入 `build` 分组。

| 范围 | 实测结果 |
| --- | --- |
| 探针定向测试 | `build -k test_build_source_probe -q`：16 项通过，覆盖静态内容、内嵌 JSON、public_json page／offset／cursor、header/session、认证／挑战／429、无数据分支、POST／模板忽略、预算、脱敏、显式 URL、`data-*` 候选、sidecar／JSON-LD、非法输入、依赖／传输错误 |
| 构建分组 | `run.py build -q`：250 项通过（新增 16 项后；含 `test_builds` 94、`test_build_check` 10、`test_build_tools` 17） |
| 测试运行器分组 | `run.py runner -q`：24 项通过，分组覆盖完整发现检查通过 |
| 全量并行（附加） | `run.py all -q`：1,340 项分 4 分片，分片 1／2／4 通过（262／391／360 项），分片 3 的 327 项中 `test_rebuild_reuses_build_budget_and_is_idempotent` 在并行负载下停在 `VALIDATING`（10.87 秒）；定向串行复跑通过（2.10 秒），与本次探针改动无路径交集，保留为重负载时序波动记录 |
| 静态检查 | `python -m uv run --project app --extra dev --frozen --no-sync ruff check app`：全量通过；新增模块与测试单独检查通过 |
| 本机 HTTP 冒烟 | 临时回环服务器：`--probe` 1 次 GET，返回 JSON；`items_path=products`、`page_param`、`url_field=url`、结论 `use_existing_source/public_json`，`--out` 文件写入成功 |
| 文档检查 | `python scripts/check_docs_links.py --require-tracked`：341 文件／3,665 链接通过；`python scripts/check_examples.py` 通过；`python scripts/export_docs.py` 导出 353 文件，`--check dist/ai-ecom-crawler-docs.zip` 复核通过 |
| 常驻入口 | `python scripts/serve_dev.py restart` 后 status 显示 8765 与当前工作区代码一致；`GET /api/health`、`GET /api/system`、`GET /workbench` 均返回 200；启动日志无异常；未运行真实站点采集或模型构建 |
| 范围边界 | 未改运行期规则 schema、执行器、账本、工作台或导出；未实现 POST／GraphQL／会话／签名；未新增规则生成；旧 probe 子命令未改行为 |

### 边界与回退

离线扫描只解析保存 HTML，不下载外链脚本；单块内嵌 JSON 超过 1 MiB、非法 JSON 或 `window.X = {...}` 不会被建议为 `embedded_json`。根数组 JSON 不是现行 `public_json` 可用的 `items_path`，探针标记 `root_list` 而不建议默认来源。探测返回 403、401、挑战或 429 时只作为访问边界或切换路径证据，不绕过；探测失败时报告仍可读，`--probe` 依赖缺失或输入非法才返回退出码 2。回退按提交撤回新模块、子命令注册、工作区指导和文档改动，无需数据迁移。

## 回退

按提交移除 `build_source_probe.py`、其测试和 `build_tools` 子命令注册，撤回 `builds.py` 工具指导行与相关文档；旧样本、规则、账本和运行数据不受影响。
