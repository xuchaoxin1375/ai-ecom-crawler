---
title: 首次接入自动采集沿用任务限额与浏览器许可
spec_id: SPEC-177
document_type: spec
status: verified
owner: OpenCode
design: ../93-接入构建可见浏览器协助设计.md
updated: 2026-12-21
---

# SPEC-177 首次接入自动采集沿用任务限额与浏览器许可

首次接入构建验证通过并激活后，宿主会按任务当前规则自动创建首个采集运行。该运行目前由 `BuildManager` 在 `builds.py` 的 `auto_collect` 分支单独拼装：限额取全局采集策略或 `TARGET_COLLECTION_LIMITS`，速率只合并全局与站点策略，且从未传入任务定义 `browser_assist`。任务表单里配置的限额、速率和有头浏览器许可在自动采集运行时被丢弃，并可能绕过普通启动的有头许可门禁与无限额确认。

本切片只让自动采集与普通启动共用任务运行配置解析，并让自动采集遵守同一权限与限额前置条件；不改变自动采集的触发时机、规则修复复跑或采集执行器。

## 当前实现与证据

2026-12-21 只读代码核对，未创建真实运行或调用模型：

- `app/src/ecom_crawler/web/workbench_api.py` 的 `start_workbench_task` 读取任务 `limits`（`max_urls`、`max_products`、`max_seconds`、`concurrency`、`per_domain_rps`、`delay_ms`、`max_attempts`、`max_navigation`），合并模式默认与站点策略，并向 `build_task` 传入 `browser_assist=definition.browser_assist`；有头门禁返回 `409 HEADFUL_FORBIDDEN`，正式无限额需显式 `acknowledge_unlimited`。
- `app/src/ecom_crawler/builds.py` 的 `_finalize` 自动采集分支按 `formal_collection_limits(collection_policy)` 或 `TARGET_COLLECTION_LIMITS[mode]` 生成限额，只合并 `default_rate_overrides` 与站点策略；未读取 `definition.limits`，未传入 `browser_assist`，`request_json` 也不记录 `rate_policy` 与 `browser_assist`。
- `app/src/ecom_crawler/runtime/worker.py` 的 `_browser_headless_override` 在运行快照缺少 `browser_assist` 时返回 `None`，即完全按规则 `fetch.browser.headless` 执行。任务未开放有头许可时，规则要求有头仍可能由自动采集创建并尝试有头运行；任务开放许可时，`stealth` 规则也不会因任务许可而切换到有头窗口。
- 新任务默认 `collection_mode=sample`，但任务可在接入前改为正式或调整限额；正式模式的默认限额为不限（`max_urls`／`max_products`／`max_seconds` 为空），普通启动要求确认，自动采集没有确认入口。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 抽取共享的任务运行配置解析 | OpenCode | VERIFIED | `app/src/ecom_crawler/web/workbench_api.py`、`app/src/ecom_crawler/web/workbench_views.py`、`app/src/ecom_crawler/builds.py`、必要时新增 `app/src/ecom_crawler/workbench_run_config.py`、`app/tests/test_workbench.py` |
| T2 自动采集使用同一解析结果和权限门禁 | OpenCode | VERIFIED | `app/src/ecom_crawler/builds.py`、`app/src/ecom_crawler/execution.py`、`app/tests/test_builds.py` |
| T3 回归、文档与索引 | OpenCode | VERIFIED | 本页、`docs/93-接入构建可见浏览器协助设计.md`（仅补自动采集段）、`docs/19-采集规则与任务运行时.md`、后端相关测试 |

现有 `_workbench_effective_limits` 只服务启动预览；实现时以一个共享解析入口返回有效限额、速率配置、`max_attempts` 与 `browser_assist`，供预览、普通启动和自动采集共用，避免继续保留第二套合并规则。允许修改路径不含采集执行器、规则校验、构建队列、`site_rules` 兼容路径或任务导出。

## 设计说明与机制图

任务定义仍是 `limits`、`collection_mode` 与 `browser_assist` 的唯一真源。解析入口读取任务定义、采集策略与站点速率策略，显式任务值优先（显式 `null` 仍表示不限），缺失键按模式回退：`sample` 取 `SAMPLE_COLLECTION_LIMITS`，`formal` 取 `formal_collection_limits`；速率、重试和 `max_navigation` 沿用普通启动现有语义。

自动采集在构建验证通过、规则激活后按当前任务定义解析一次配置并写入新运行快照：`limits`、`rate_policy`、`browser_assist`、`collection_mode` 同时进入任务与 `request_json`，运行详情可核对。若规则要求有头浏览器而任务未开启 `browser_assist`，不创建运行，在 `validation.auto_collect` 记录 `skipped` 与具体原因，不写运行映射；开启许可时按现有 worker 规则生效（`stealth` 覆盖为有头，普通 `browser` 沿用规则）。若正式采集解析结果仍含未设置的上限，视为普通启动的无限额确认缺口，不自动创建无限额正式运行，记录跳过原因并提示手动启动确认。

```mermaid
flowchart LR
  A["接入构建验证通过并激活"] --> B["按当前任务解析<br/>限额与速率与浏览器许可"]
  B --> C{"规则要求有头<br/>且任务未许可？"}
  C -->|是| D["跳过自动采集<br/>记录原因，不建运行"]
  C -->|否| E{"正式采集存在<br/>未设置上限？"}
  E -->|是| D
  E -->|否| F["创建运行并写入<br/>同一份配置快照"]
  F --> G["Worker 按快照限速<br/>与浏览器许可执行"]
```

## 验收条件

- **AC-01 配置解析统一（MUST）**：同一任务在启动预览、普通启动与自动采集解析出的 `max_urls`、`max_products`、`max_seconds`、`concurrency`、`per_domain_rps`、`delay_ms`、`max_attempts`、`max_navigation` 与 `browser_assist` 一致；任务显式值优先（含显式 `null` 表示不限），缺失键按采集模式回退；修改任务限额后新自动采集立即使用新值，旧运行快照不变。
- **AC-02 自动采集快照完整（MUST）**：任务验证通过后创建的自动采集运行在 `task.limits`、`task.input["rate_policy"]`、`task.input["browser_assist"]` 与 `request_json` 中保存同一份解析结果与 `collection_mode`；任务采集限额为自定义值时，运行限额不回落为全局默认；`sample` 与 `formal` 两种模式分别符合各自默认语义。
- **AC-03 有头许可门禁（MUST）**：`browser_assist=false` 且规则要求有头时，自动采集不创建运行和任务映射，`validation.auto_collect.status=skipped` 并写明有头许可原因；普通启动仍返回 `409 HEADFUL_FORBIDDEN`。`browser_assist=true` 时运行快照记录 `browser_assist=true`，`stealth` 引擎按现有覆盖规则有头启动，`browser` 引擎保持规则默认，无头规则在许可关闭时仍强制无头。
- **AC-04 正式无限额前置（MUST）**：解析结果为正式采集且 `max_urls`、`max_products`、`max_seconds` 任一为空（未设置上限）时，自动采集不创建运行，记录跳过原因并指向手动启动确认；任务或正式策略给出完整上限时正常自动采集。普通启动的 `FORMAL_LIMITS_ACK_REQUIRED` 行为不变。
- **AC-05 范围与兼容（MUST）**：自动采集触发条件、规则激活与构建状态机、`sample` 与 `formal` 的既有普通启动行为、反馈复跑与定向样本启动语义不变；旧任务缺少 `limits` 或 `browser_assist` 字段时按共享解析的默认值兼容处理；无数据库迁移。
- **AC-06 验证与回归（MUST）**：新增后端回归覆盖任务自定义限额、正式与样本模式、有头许可允许／拒绝、正式无限额跳过，且修复前能复现失败、修复后通过；相关后端分组（`api`、`build`、`runtime` 受影响用例）与 `ruff check app` 通过；无真实站点或模型调用。

## 验证方式与证据

- 后端使用现有 `app/tests/test_builds.py` 的 `FakeBuildAdapter`、`TestClient` 与临时账本夹具，以及 `app/tests/test_workbench.py` 的任务启动／预览夹具。
- 定向验证先加入失败用例，确认旧实现自动采集忽略自定义限额、忽略 `browser_assist` 并可为要求有头的规则创建运行；修复后复跑同一组用例。
- 验证记录写入本页并同步规格索引与交接；回退只需撤回解析入口抽取与自动采集分支改动，无迁移或历史数据变化。

## 验证记录

2026-12-21，Windows、Python 3.13，基线 `1ae11dc`，本地临时账本、回环夹具与 `FakeBuildAdapter`；未调用模型或真实站点。

实现落点：

- 新增 `app/src/ecom_crawler/workbench_run_config.py` 的 `resolve_workbench_run_config`，统一解析任务限额（任务显式值优先、模式回退、定向与样本调整）、速率策略、`max_attempts`、`max_navigation` 与 `browser_assist`；启动预览、普通启动和首次接入自动采集共用该入口。
- 自动采集按当前任务定义解析并写入运行快照：`task.limits`、`task.input["rate_policy"]`、`task.input["browser_assist"]` 与 `request_json` 中的 `limits`、`rate_policy`、`browser_assist`、`collection_mode` 一致。
- 规则要求有头而当前任务未开启 `browser_assist` 时跳过自动采集，记录 `validation.auto_collect.status=skipped` 与原因，不创建运行和任务映射；正式采集解析结果存在未设置上限时同样跳过并记录原因。
- 文档补充 [93](../93-接入构建可见浏览器协助设计.md) 与 [19](../19-采集规则与任务运行时.md)。

| 项目 | 观察 | 判定 |
| --- | --- | --- |
| 修复前定向回归 | 新增 4 项选题全部失败：样本自动采集限额为 100 而非任务 7、正式自动采集忽略显式 12 而非无限额跳过、无许可的有头规则仍创建运行 | 已复现 |
| 修复后定向回归 | 上表 4 项通过：样本自定义限额、速率、`browser_assist` 快照与 `request_json`；正式显式限额自动采集；正式无限额跳过；任务许可中途关闭时有头规则跳过且无运行映射 | 通过 |
| 后端 `build` 分组 | 228 项通过，含 `test_builds` 88 项，耗时 27.497 秒 | 通过 |
| 后端 `api` 分组 | 527 项通过，耗时 74.749 秒；含 `test_workbench` 113 项 | 通过 |
| 后端 `runtime` 定向 | `test_execution`、`test_control_flow`、`test_stealth` 共 64 项通过，耗时 21.403 秒 | 通过 |
| 静态检查 | `ruff check app` 全部通过 | 通过 |
| 文档检查 | 链接、示例与导出复核见提交前记录；新增规格与索引链接可解析 | 通过 |
| 范围边界 | 未改前端、数据库结构、构建队列、规则验证与普通启动对外错误码；未调用真实模型或站点 | 符合 AC-05 |

2026-12-21 验收复核以 `fa54f0a` 为基线。定向用例核对自动采集请求和运行记录的完整 `limits` 与 `rate_policy`，复现请求只保留三个采集上限，遗漏重试次数 `3`、导航上限 `5`、并发和延迟字段。改用入队任务的限额快照后定向用例通过。`api` 539 项、`build` 234 项、`runtime` 184 项和 Ruff 通过，未调用真实站点或模型。

### 边界与回退

自动采集仍按既有触发条件在构建验证通过并激活后创建运行；本切片只改变配置来源与跳过前置，不改变采集状态机或运行器。旧任务缺少 `limits` 或 `browser_assist` 字段时按共享解析默认值兼容。回退撤回共享解析模块与三处调用改动即可，无数据库迁移，历史运行、构建与规则保留。
