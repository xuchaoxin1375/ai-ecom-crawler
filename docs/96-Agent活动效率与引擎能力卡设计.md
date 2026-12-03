---
title: Agent 活动效率与引擎能力卡设计
document_type: design
status: draft
updated: 2026-12-03
---

# Agent 活动效率与引擎能力卡设计

> **状态（2026-12-03）**：P0 引擎能力卡和确定性活动效率报告已验收；P1 趋势对照、P2 可选模型复盘仍为设计草案，未获准实现。本文定义目标、边界、数据口径和分阶段方案，不授权 P1／P2 实现；确认后另立后续 SPEC。
> 本文补充[采集路径与运行复盘设计](95-采集路径与运行复盘设计.md)：95 关注**运行结果**，本文关注**构建 Agent 的活动效率**和**规则编写所需的引擎能力**。两者共享证据边界，但不合并为同一个复盘。

## 用途与边界

### 要解决的问题

编写采集规则前，构建 Agent 必须知道当前采集引擎：

- 支持哪些发现来源和推进方式。
- 静态、浏览器、stealth、JS 渲染分别适用于什么情况。
- 字段提取、校验、输出和停止语义的边界。
- 哪些能力只是契约草案、fixture 验证或已知缺口。

当前这些信息分散在 `19`、`22`、`37`、`20` 和多份 ADR 中，构建 Agent 只收到 `input/`、`work/` 和声明的 skills，不能自动读取整仓文档。结果是：

- 简报写得含糊时，Agent 容易重复试错或选择不适用的引擎。
- 同一个能力缺口可能在多次构建中重复消耗预算。
- 活动时间线已经记录了思考、工具、阶段、修复和错误，但没有被系统地转成“指令／工具／流程问题”。
- 人工复盘后改了什么、下一次是否变好，没有统一对照。

### 覆盖范围

| 切片 | 内容 | 是否调用模型 |
| --- | --- | --- |
| P0 引擎能力卡 | 一份短小、版本化、可注入构建简报的引擎能力说明；检查来源链接和必备章节 | 否 |
| P0 活动效率报告 | 构建结束后从 trace／activity／validation 生成确定性效率报告和待复核信号 | 否 |
| P1 趋势与对照 | 同站点／同类构建的指标趋势、能力卡过期检测和评审清单 | 否 |
| P2 可选模型复盘 | 在结构化事实之上，由独立任务给出低置信度建议 | 是，显式触发 |

### 不覆盖

- 不让模型自动修改 brief、skill、代码、规则或 tests。
- 不在正式采集 worker 内调用模型，不改变 `runtime.llm_calls=0`。
- 不把整页 HTML、完整工具输出、私密 reasoning、Cookie、请求头或凭据写入报告。
- 不把“工具调用少”直接等同于“效率高”，也不把单次构建的异常当成系统缺陷。
- 不替代[用户角色与职责](31-用户角色与职责.md)的 `verified`、业务验收和人工复核。
- 不新增运行时采集来源或改变规则 schema；能力卡只描述现状。

## 现状

### 已有证据

| 证据 | 内容 | 现在怎么用 |
| --- | --- | --- |
| `out/trace.json` | 模型、outcome、tokens、cost、工具名／状态／耗时、阶段、修复轮次、validation | 构建详情、`trace.md` 下载、人工排障 |
| `out/agent-activity.jsonl` | 构建时间线的归一化活动行 | 构建详情时间线；不自动分析 |
| `out/evidence/build-notes.md` | Agent 自述改了什么、样本、选择器、技能加载和限制 | 主要供人工和下一次候选修复回放读取 |
| `input/build-task.json` | 目标、预算、权限、skills 清单 | 构建输入和审计 |
| `validation.json` / `change-summary.json` | 主机验证和变更摘要 | 修复回放与人工复核 |
| `out/prompts.jsonl` | 启动指令、简报、补充指令 | 解释 Agent 看到了什么 |
| `docs/30-经验教训.md` | 项目级手工经验 | 开发 Agent 在仓库上下文中阅读；没有自动注入 |

### 关键缺口

- 没有“引擎能力卡”，构建简报与代码能力之间靠人工同步。
- 没有确定性的活动效率报告；`trace.json` 有计数，但没有待复核信号、证据引用和对照口径。
- 构建 Agent 不能自动读仓库文档；`docs/37` 明确构建只使用 `input/`、`out/`、`work/` 和声明的 skills，复用历史结论要人工写入 brief 或 `input/docs/`。
- 构建到构建的回放只覆盖同一候选的修复，不是跨构建、跨站点的经验库。
- `docs/30` 是人工正本，没有自动写入、检索、过期或生效验证。
- Scrapling 官方 skill 已安装，但仓库 `AGENTS.md` 没有显式路由；开发 Agent 是否读取取决于当次任务上下文。

### Scrapling skill 的可用性

当前本机把 `scrapling-official` 以 junction 链接到：

- `~/.agents/skills/scrapling-official`
- `~/.config/opencode/skills/scrapling-official`

开发 Agent 可以通过 skill 工具读取；构建 Agent 的 skills 根包含 `~/.agents/skills`，`docs/37` 也把 `scrapling-official` 列入常用技能。它描述 Scrapling 框架本身，不自动等于本项目的采集引擎能力；本项目的实际行为仍以 `19`、`22`、`37` 和运行时代码为准。

## 角色与权限

| 角色 | 可以读什么 | 可以改什么 | 不能做什么 |
| --- | --- | --- | --- |
| 开发 Agent | 本仓库文档、代码、测试、skills，包括 `scrapling-official` | 应用代码、文档、测试、brief／skill 源文件（人工确认后） | 不进入应用运行时；不自动改规则或生产数据；不替代验收 |
| 构建 Agent | `input/`、`work/`、`out/`、声明的 skills | 构建工作区内的规则、证据和 notes | 不读整仓文档；不改仓库；不执行正式采集 |
| 采集执行器（worker） | 已保存规则、任务账本 | 运行记录、工作项、结果 | 不调用 LLM；不生成或修改规则 |
| 人工评审者 | 构建报告、trace、样例、能力卡 | 评审结论、缺陷归类、改进优先级 | Agent 不能代替其 `verified` 或业务判断 |

`scrapling-official` 是第三方上游 skill，保持原样，不复制、不改写。开发 Agent 按需读取；构建 Agent 通过 skills 根读取，是否加载由构建简报和任务决定。构建记录继续保存 skills 清单和 `SKILL.md` 哈希，用于复盘版本差异。

## 目标模型

```mermaid
flowchart TD
    S["scrapling-official<br/>上游框架 skill"] -. "按需参考" .-> A
    A["引擎能力卡<br/>版本 + 来源链接"] --> B["构建简报<br/>input/engine-capabilities.md"]
    B --> C["构建 Agent 活动<br/>trace / agent-activity / build-notes"]
    C --> D["确定性活动效率报告<br/>agent-efficiency.json / .md"]
    D --> E{"人工或开发 Agent 评审"}
    E -->|"能力或文档缺口"| A
    E -->|"brief / skill 低效"| F["修改简报或 skill"]
    E -->|"工具 / 验证 / 代码问题"| G["修改宿主或工具"]
    F --> H["下一次同站点或同类构建"]
    G --> H
    H --> C
    E -->|"稳定结论"| I["docs/30、spec 或 skill"]
```

基本原则：

- 能力卡是“当前引擎能力”的摘要，不是运行时规则，也不替代正文。
- 活动报告是“待复核信号”，不是缺陷判决，更不能自动触发修改。
- 每次改进只改一个层，下一次构建用同一组指标对照。
- 长期结论人工写入 `docs/30`、spec 或 skill；不自动写仓库。

## 提示词分层与优先级

构建 Agent 的上下文按职责分层，避免整仓注入，也避免多处重复后互相覆盖：

| 层 | 来源 | 负责什么 | 不负责什么 |
| --- | --- | --- | --- |
| 引擎事实 | `input/engine-capabilities.md` | 当前支持哪些发现、推进、获取、提取和停止能力 | 不写站点范围、市场或样本 |
| 任务 | `input/build-brief.md`／`repair-brief.md`／`rebuild-brief.md` | 站点、入口、市场、预算、样本、修复上下文和本次覆盖 | 不重新定义引擎能力 |
| 工作区 | `work/AGENTS.md` | 读写边界、权限、自我检查、输出路径和冲突处理 | 不写站点专属选择器 |
| 通用方法 | 声明的 skills（`product-crawl-workflow`、`resilient-browser-fetch`、`scrapling-official` 等） | 通用抓取、浏览器、框架方法 | 不承诺本项目支持某个能力 |

冲突处理：

- 通用 skill 与本文件或 brief 冲突时，以 `work/AGENTS.md` 和 brief 为准，并把冲突写入 `build-notes.md`。
- brief 与能力卡对“引擎是否支持某能力”冲突时，不猜测；用有界样本验证并记录冲突。brief 可以缩窄任务范围，不能静默扩大引擎能力。
- 能力卡是引擎事实的摘要；来源文档或运行时代码变化时更新卡并升版本。P1 再做自动过期检测。
- `build-task.json` 的 skills 清单只表示可用上下文，不表示每个 skill 都会被加载或适用。

## P0：引擎能力卡

### 目标

让构建 Agent 在写规则前拿到一份短小、可版本化、来源可追溯的引擎能力说明，减少因不知道能力边界而产生的试错。

### 文件与结构

建议新增 `docs/engine/engine-capabilities.md`，只做“能力摘要”，不复制正文。必备章节：

| 章节 | 内容 |
| --- | --- |
| 元信息 | 版本、更新时间、适用运行时、来源文档和代码入口 |
| 发现 | `sitemap`、`listing`、`html_index`、`public_json`、`shopify_json`、`adapter` 的支持范围 |
| 推进 | `page_param`、`next_link`、`load_more`、`infinite_scroll`、offset、cursor 和 `none` 的边界 |
| 获取 | static、browser、stealth、JS 渲染、挑战页、出口和会话能力 |
| 提取与校验 | 字段来源、CSS／XPath、选择器预检、描述状态、失败分类 |
| 输出与停止 | discovery／product 结果、计数、预算、自然结束和截断 |
| 已知缺口 | 仅 fixture、仅契约、未验证或明确不支持的能力 |
| 参考 | `19`、`22`、`37`、`20`、ADR 0021／0022 和 `scrapling-official` |

建议目标长度 4–6 KB，最多 8 KB；只写“能不能、怎么用、边界在哪”，不展开完整教程。

### 注入方式

- 构建管理器把能力卡复制到工作区 `input/engine-capabilities.md`。
- `input/build-task.json` 记录 `engine_capabilities`：版本、`sha256`、源路径和注入时间。
- 构建简报要求 Agent 在规划发现前阅读能力卡；`build-notes.md` 记录实际读取的版本。
- 旧构建没有该字段时按“未注入”处理，不补写历史工作区。
- 能力卡缺失或哈希不一致时，构建可以继续，但记录 warning，并写入 `validation` 或构建 notes 的数据缺口。

### 维护与新鲜度

P0 先人工维护，再加机器检查：

- 检查脚本验证必备章节、版本、来源链接存在，且不超过大小上限。
- 能力卡版本变化时，构建记录保存版本和哈希。
- 修改 `19`、`22`、`37`、`20` 或运行时能力后，同一 PR 必须人工确认能力卡是否要更新；P1 再考虑自动检测来源文档变更并提示过期。
- 不自动从代码生成完整能力卡；自动生成容易把实现细节或未验证路径写成承诺。

### 与 Scrapling skill 的关系

- 能力卡负责“本项目实际支持什么”；`scrapling-official` 负责“Scrapling 框架本身怎么用”。
- 构建 Agent 需要框架细节时可加载 `scrapling-official`；不能把上游示例直接当作本项目规则。
- 开发 Agent 排查引擎能力时，先读能力卡和相关正文，再按需读取 `scrapling-official`，避免把上游版本行为当成本项目现状。

## P0：确定性活动效率报告

### 目标

在一次构建结束后，把现有 trace 和 validation 转成可读、可对照、可引用的效率报告，帮助人定位“指令、工具、验证或预算”的问题；不调用模型，不自动改任何东西。

### 产物

新增 `<out-root>/builds/<build_id>/out/evidence/agent-efficiency.json` 和 `.md`：

- JSON 是机器可读的稳定契约，供 API、开发 Agent 和后续趋势比较使用。
- Markdown 是同一数据的短摘要，供人工阅读。
- 报告生成失败不影响构建状态；记录日志，允许按需重算。
- 旧构建没有报告时，API 可以从现有 trace 按需计算，不要求回填文件。

### 输入

| 输入 | 用途 |
| --- | --- |
| `out/trace.json` | 模型、outcome、tokens、cost、工具状态和耗时、阶段、修复轮次 |
| `out/agent-activity.jsonl` | 活动时间线索引和缺失检查 |
| `input/build-task.json` | 预算、skills、能力卡版本、任务标识 |
| `input/runtime.json` | 构建 Python 来源、共享 crawl 基线版本、包数和关键包 |
| `validation.json` / `change-summary.json` | 预检、验证失败、修复和变更结果 |
| `out/evidence/build-notes.md` | 只读取有界摘要，用于解释和缺口，不做关键词判决 |
| `out/plan/rule.yaml` | 判断是否产出规则；只记录存在性、mtime 和哈希，不读正文到报告 |

报告不读取整页 HTML、原始 `session.ndjson`、Cookie、请求头或私密 reasoning。

### 指标

| 指标 | 口径 |
| --- | --- |
| `tools.total` / `failed` / `nonzero_exit` / `failure_rate` | 来自 trace 工具条目；`failed` 合并 status 非 `completed` 与非零 `exit`；`nonzero_exit` 单独计数 |
| `tools.by_tool` | 按工具名计数，最多列出前 10 个 |
| `tools.slowest` | 按 `duration_ms` 排序，最多 5 条；只保留工具名、耗时和 trace 索引 |
| `messages` / `phases` | 可见消息数、阶段事件数 |
| `time_to_rule_ms` | `rule.yaml` mtime 与构建开始时间差；不可得时为 `null` |
| `repairs.rounds` / `limit` | 来自 trace 修复记录 |
| `validation.status` / `reasons` | 来自 validation；只保留状态、原因码和有界摘要 |
| `budget.used_ratio` / `exhausted` | 任务预算和实际耗时／tokens；不可得时为 `null` |
| `tokens` / `cost` | 来自 trace；缺失时为 `null` |
| `runtime` | 来自 `input/runtime.json`；记录构建 Python、来源、基线版本、包数和错误；旧构建为 `recorded=false` |
| `signals[]` | 确定性规则产生的待复核项，见下表 |
| `limitations[]` | trace 缺失、reasoning 未保留、旧构建、数据截断等 |

### 构建运行时（2026-12-03 补充）

- 构建优先使用 `ECOM_BUILD_PYTHON`，其次使用共享 crawl 基线（`CRAWL_BASE_HOME` 或平台默认路径），最后回退宿主 app Python。
- 构建 shell 的 `PATH` 首位是构建 Python 目录；`check_rule.py` 也会切换到该解释器，避免裸 `python` 命中系统 Python。
- 基线不可用时，`runtime.json` 记录错误并产生 `crawl_baseline_missing`，但不自动安装包或创建 venv。

### 待复核信号

| code | 触发条件 | 默认级别 | 说明 |
| --- | --- | --- | --- |
| `trace_missing` | 没有 trace 或工具条目为空 | info | 只能看构建结果，不能做活动复盘 |
| `engine_card_missing` | `build-task.json` 没有能力卡版本或注入标记 | review | 本次构建可能缺少能力边界 |
| `engine_card_stale` | 能力卡版本与当前主版本不一致 | review | 旧构建或未更新注入 |
| `no_rule_output` | 终态没有 `out/plan/rule.yaml` | high | 构建没有可验证规则 |
| `failed_tools` | 工具 status 非 `completed` 或 `exit` 非零 | review | 列出失败工具名；高失败率升级为 high |
| `high_tool_failure_rate` | 失败率 ≥ 20% 且工具数 ≥ 5 | high | 可能是工具、权限或指令问题 |
| `missing_dependency` | 工具输出含 `No module named '...'` | review | 列出缺失模块和 trace 索引；优先检查构建 Python 是否接上 crawl 基线 |
| `crawl_baseline_missing` | `runtime.json` 记录基线不可用 | review | 采集库可能缺失；不自动安装，先修运行时 |
| `self_check_failed` | shell／execute 非零退出且输出含 `ERROR:`／`FAILED:` | high | 自检已报错，构建不应继续宣称完成 |
| `late_rule_output` | 首次规则出现时已用至少 80% 时长预算 | review | 说明探索或写规则过慢，后续易被预算截断 |
| `auto_repair_used` | 修复轮次 > 0 | review | 结合验证原因看是否可提前预检 |
| `validation_failed` | validation 非通过 | review | 记录原因码，不推断根因 |
| `budget_exhausted` | 预算停止或使用率 ≥ 90% | review | 区分模型慢、试错多或任务过大 |
| `scrapling_skill_unavailable` | skills 清单没有 `scrapling-official` | info | 只说明框架 skill 不在本次上下文；不代表引擎不可用 |

信号是“值得人工看一眼”，不是“系统有缺陷”。每个信号必须带证据引用（trace 索引、validation 字段或文件存在性），不能只给一句判断。

### 报告结构草案

```json
{
  "schema_version": 3,
  "build_id": "build-...",
  "generated_at": "2026-12-03T12:00:00Z",
  "generated_by": "host",
  "llm_calls": 0,
  "engine_capabilities": {
    "version": "2026.12.03-2",
    "sha256": "...",
    "injected": true
  },
  "runtime": {
    "recorded": true,
    "available": true,
    "build_python": "C:/crawl-base/.venv/Scripts/python.exe",
    "source": "crawl_baseline",
    "package_hints": ["requests", "lxml", "playwright"],
    "crawl_baseline": {
      "available": true,
      "version": "2026.11.20",
      "package_count": 37,
      "browser": "installed",
      "error": null
    }
  },
  "tools": {
    "total": 42,
    "failed": 3,
    "nonzero_exit": 2,
    "failure_rate": 0.071,
    "by_tool": {"shell": 18, "read": 12, "edit": 5},
    "slowest": [{"tool": "shell", "duration_ms": 12000, "trace_index": 17}]
  },
  "timing": {"time_to_rule_ms": 91000},
  "repairs": {"rounds": 1, "limit": 1},
  "validation": {"status": "FAILED", "reasons": ["selector_not_found"]},
  "budget": {"used_ratio": 0.82, "exhausted": false},
  "signals": [
    {
      "code": "failed_tools",
      "severity": "review",
      "summary": "3 次工具失败，集中在 shell",
      "evidence": {"trace_indexes": [4, 9, 17]}
    }
  ],
  "limitations": ["reasoning not retained"]
}
```

### 界面与接口

- 建议新增只读 `GET /api/builds/{build_id}/efficiency`，返回报告；不存在时按需计算，旧构建缺字段返回 `available=false` 或部分报告。
- 构建详情增加折叠的“效率观察”卡：摘要行、信号列表、指标表、trace 链接；不新增顶级页签。
- 开发 Agent 通过 API 或 `out/evidence/agent-efficiency.json` 读取；不要求读原始 trace。
- 报告不进入规则包，不作为规则验证证据。

## P1：趋势与对照

P1 只做确定性聚合，不调用模型：

- 同一站点、同一任务或同类站点的多次构建对比：工具失败率、首次规则时间、修复轮次、预算使用率。
- 能力卡版本和 skills 版本对照，标记“不同版本不可直接比较”。
- 评审清单：一次构建最多 3 个待复核项，要求给出证据和下一步实验。
- 能力卡过期提示：来源文档或运行时能力变更后提醒维护者。
- 改进项记录：改了什么、预期影响、下一次对照结果；没有基线不声称提效。

## P2：可选模型复盘

只有在 P0/P1 数据稳定后才考虑：

- 显式触发，独立任务，不在 worker 内运行。
- 输入是脱敏的结构化报告、有限样例和构建简报摘要，不喂完整页面、完整工具输出或 reasoning。
- 输出是 `proposed` 建议，必须带证据引用、置信度和验证方法。
- JSON Schema 校验失败或含疑似凭据时拒绝保存。
- 不自动改规则、brief、skill、代码或任务状态；人工审核后才进入 P3 式经验。

## 失败、回滚与安全

| 风险 | 处理 |
| --- | --- |
| 报告生成失败 | 不影响构建；记录日志；允许重算 |
| 旧构建缺 trace／字段 | 返回部分报告或不可用，不伪造指标 |
| 能力卡过期 | 记录版本和 warning；不静默使用旧能力承诺 |
| 单次构建过拟合 | 报告只给信号；至少同站点或同类两次对照后才确认改进 |
| 指标被“优化”成少调用工具 | 同时看输出质量、验证通过率和人工复核，不把工具数当唯一目标 |
| 报告泄露页面或凭据 | 只保留计数、工具名、索引和有界摘要；沿用 trace 脱敏 |
| Scrapling skill 缺失或版本漂移 | 记录 skills 清单和 `SKILL.md` 哈希；不阻塞构建，不把上游行为当本项目保证 |
| 自动改提示词造成回归 | P0/P1 不自动改；改动走 review、版本和下一次对照 |

回滚：P0 只新增能力卡、报告和只读接口；移除路由、报告生成和卡片注入即可回到现状，不改变账本、规则或运行结果。

## 验证与验收

### P0

- 能力卡：必备章节、版本、来源链接和大小检查通过；注入后 `build-task.json` 有版本和哈希；构建 notes 记录版本。
- 报告：用现有 `trace.json` 的构建生成报告，工具计数、失败数、修复轮次、validation 状态与 trace 一致；旧构建缺字段时返回部分报告或不可用。
- 安全：报告不含 reasoning、完整工具输出、HTML、Cookie 或凭据；大小上限生效。
- 路由：仓库 `AGENTS.md` 显式列出 `scrapling-official`；开发 Agent 能加载；构建 skills 清单记录其可用性。
- 测试：报告生成、能力卡检查、构建注入和 API 的单元／集成测试通过；不调用模型。
- 文档：`docs/96`、SPEC-96、`docs/19`、`docs/22`、`docs/37`、`docs/30` 的相关链接和术语一致。

### P1

- 两次同站点／同类构建可对比；版本不同时明确标记不可直接比较。
- 评审项和改进行动可追溯，下一次构建有前后对照。
- 能力卡过期提示和来源链接检查通过。

### P2

- 用 fake 模型验证状态机、Schema、失败隔离和并发保护；真实模型调用需单独授权和预算。
- 报告明确“建议，未验证”，不改变任务、规则或构建状态。

## 已确认决策（2026-12-03）

| 问题 | 推荐 | 备选 |
| --- | --- | --- |
| 能力卡位置 | `docs/engine/engine-capabilities.md` | 放进 `docs/37` 的章节 |
| 能力卡格式 | Markdown + 机器检查 | YAML／JSON 生成 Markdown |
| 能力卡注入 | 宿主复制到 `input/engine-capabilities.md` | 让构建 Agent 只读仓库文档 |
| P0 是否含界面 | 只做只读 API + 构建详情折叠卡（SHOULD） | 只做 sidecar，不做界面 |
| 报告触发 | 构建终态自动生成，失败不影响构建 | 只在打开页面时计算 |
| 报告保留 | 跟构建工作区，构建清理时一起清理 | 长期独立保存 |
| Scrapling skill | 开发 Agent 显式路由，构建 Agent 按需加载 | 强制每次构建加载 |
| 改进确认门槛 | 至少同站点／同类两次对照 | 单次构建即确认 |

## 关联文档

- [采集规则与任务运行时](19-采集规则与任务运行时.md)：引擎、工作项、并行和存储的实际行为。
- [网址发现与分页策略](22-网址发现与分页策略.md)：来源、推进、判型、停止和证据。
- [构建 Agent Harness 集成与使用说明](37-构建Agent-Harness集成与使用说明.md)：工作区、输入输出、skills 和权限边界。
- [构建环境与依赖基线](20-构建环境与依赖基线.md)：构建依赖和网络边界。
- [Agent 对话时间线与输入提示词设计](83-Agent对话时间线与输入提示词设计.md)：prompts、trace 和活动时间线。
- [Agent 时间线 Diff 与 Thinking 展示设计](84-Agent时间线Diff与Thinking展示设计.md)：trace 工具条目、diff 和 reasoning 边界。
- [采集路径与运行复盘设计](95-采集路径与运行复盘设计.md)：运行结果复盘；与本文的活动效率复盘分开。
- [用户角色与职责](31-用户角色与职责.md)、[开发、界面与运行时概念说明](27-开发与运行时概念行话说明.md)：开发 Agent、采集 Agent、构建 Agent 和采集执行器的定义。
- [经验教训](30-经验教训.md)：项目级人工经验的正本入口。
