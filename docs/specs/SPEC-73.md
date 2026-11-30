---
title: 运行归属与虚拟运行子行
spec_id: SPEC-73
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-30
design_doc: ../73-任务运行归属与规则所有权设计.md
---

# SPEC-73 运行归属与虚拟运行子行

## 用户结果

任务下允许有多次运行，但用户不必去“最近运行”里猜哪条属于哪个任务。任务行可以展开，直接看到该任务的运行子行；默认最近 10 条，可加载全部，可按状态和类型筛选。运行从最近运行列表隐藏后，任务树下仍然可见；删除运行走回收站，恢复后回到原任务。

同时，从任务发起的接入构建、反馈复跑等新运行必须有明确的任务归属，不再产生新的“未加入任务树”运行。构建详情激活规则的文案也要说清：只改站点指针时，任务绑定不会自动更新。

## 非目标

- 不把运行做成持久树节点，不修改 `workbench_nodes` 的节点类型。
- 不迁移任务自带规则、运行规则快照和站点级规则账本；这些属于 P1。
- 不删除或重写 `site_rules`、`rule_versions`、`batch_sites.task_id/delivery_task_id`；本切片只保证新运行归属，旧批次语义保持。
- 不改变运行状态机、计数口径、worker 调度、清理层级、回收站保留期和导出白名单。
- 不为历史未分配运行猜测任务归属；只提供明确的兼容标记和手工归入入口。
- 不解除反馈修复/复跑对 `batch_id + site_key` 的现有依赖；独立任务的构建和复跑随 P1 任务自带规则处理。
- 不做运行墓碑树、跨页选择、全量运行虚拟列表或运行详情页重排。
- 不新增 `tasks.node_id` 列；本切片以 `workbench_task_runs` 作为唯一运行归属映射。

## 已确认与假设

- 目标模型见[任务运行归属与规则所有权设计](../73-任务运行归属与规则所有权设计.md)：任务自带规则、运行快照、批次只做分组导出；本 spec 只落 P0 运行归属和树展开。
- 运行归属以 `workbench_task_runs(node_id, task_id)` 为准；`UNIQUE(task_id)` 保证一次运行最多属于一个任务。
- 目录树中的运行子行是前端虚拟子行，不写 `workbench_nodes`，不改变目录/任务的移动、选择和批量清理语义。
- “从最近运行隐藏”只写 `workbench_recent_dismissals`；任务运行列表不读取该表，因此隐藏不影响任务树。
- 删除运行沿用现有 `WorkbenchCleanupDialog` 和回收站；回收站 payload 已包含 `run_links`，恢复时应写回原 `node_id`。旧回收站记录缺少归属时恢复为未分配并提示，不猜测。
- 批次站点没有任务定义的旧路径仍可能产生批次级运行；本切片不把它们强行挂到任务，只在任务树外显示“未加入任务树”。
- 构建详情激活文案修正不改变规则模型：站点指针切换与任务绑定更新仍是两个动作，规则抽屉继续提供“更新任务到…”。

## 约束与 Oracle

- 所有从任务发起的运行创建路径必须在同一事务写 `workbench_task_runs`：工作台启动、批次按任务启动、接入构建自动采集、任务内反馈复跑、克隆和样本运行。
- 接入构建请求保存 `workbench_node_id`；自动采集只在节点仍匹配 `batch_id + site_key` 时创建运行并写映射；不匹配时跳过并记录原因，不创建未分配运行。
- 反馈复跑从原运行解析 `node_id`；有映射时新运行写同一节点；原运行没有映射时保留旧批次路径并明确标记“未加入任务树”，不猜测归属。独立任务的复跑仍受现有批次依赖限制，留到 P1。
- 任务运行列表 API 从 `workbench_task_runs` 读取，按 `COALESCE(started_at, created_at) DESC` 排序；包含隐藏运行和样本运行，默认不排除任何类型，由筛选参数控制。
- 目录树接口只增加任务级计数，不内嵌完整运行列表；展开时再请求分页接口，避免大树和运行历史拖慢首屏。
- 任务树中隐藏运行仍计入 `run_count`；`running_count` 只统计 `QUEUED`、`RUNNING`、`PAUSING`、`PAUSED`、`CANCELLING` 等活跃状态。
- 前端复用现有 DataTable／菜单／清理弹窗；运行子行不参与目录拖拽和树选择模式。
- 1280 和 390 为首要对照，390 无页面级横向溢出；控制台 0 错误。
- Oracle 是 SQLite 账本、API JSON、前端可观察 DOM、现有测试和 8765 入口，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 工作台启动、批次按任务启动、接入构建自动采集、任务内反馈复跑、克隆和样本运行创建的新运行，都在同一事务写入且只写入一条 `workbench_task_runs`；同一 `task_id` 不能映射到两个节点；从任务发起的路径不新增未分配运行。 |
| AC-02 | MUST | 待接入任务启动接入构建时，构建请求保存 `workbench_node_id`；构建成功自动采集时，运行写回该任务。节点已删除、移动或站点不匹配时跳过自动采集并记录原因，不创建未分配运行。 |
| AC-03 | MUST | 反馈复跑从原运行解析任务归属；有映射时新运行写同一 `node_id`，旧运行、反馈状态和批次交付语义不变；原运行未分配时保留旧批次路径并标记“未加入任务树”，不猜测归属。 |
| AC-04 | MUST | `GET /api/workbench/tasks/{node_id}/runs?limit=10&offset=0&state=&kind=` 返回 `total`、`has_more` 和运行摘要；摘要含 `task_id`、`run_kind`、状态/结果、规则版本、结果有效性、计数、开始/结束、`is_delivery`、样本 URL 和反馈编号；未知节点 404，`limit` 限制 1～100；隐藏运行包含在结果中。 |
| AC-05 | MUST | `GET /api/workbench/tree` 的任务节点返回 `run_count` 和 `running_count`；计数包含隐藏运行和样本运行，不把完整运行数组塞进树接口；目录计数保持现有口径。 |
| AC-06 | MUST | 任务行在有运行时显示展开按钮；展开后默认加载最近 10 条，显示运行编号、状态/结果、规则版本、时间、当前交付和样本/复跑标记；支持加载更多、查看全部、状态/类型筛选、键盘操作和 390 布局；任务单击选择、双击进任务详情、目录展开/收起不回归。 |
| AC-07 | MUST | 从最近运行隐藏的运行仍在任务运行列表和 `run_count` 中；从任务子行打开清理弹窗可清理过程数据、清理采集结果或删除运行；删除后任务子树不再显示该运行，回收站恢复后回到原任务；旧回收站记录缺少归属时恢复为未分配并提示。 |
| AC-08 | MUST | 构建详情候选激活文案明确“只切换站点规则，任务绑定不会自动更新；新运行是否使用新版本取决于任务绑定”，并提供到规则抽屉更新任务的入口；不得再写“新运行会自动使用新版本”。 |
| AC-09 | MUST | 现有工作台树、最近运行、运行详情、任务详情、批次启动、样本运行、清理和导出行为不回归；相关前端和后端测试同步更新；同一 `task_id` 不出现多节点映射。 |
| AC-10 | MUST | 后端受影响分组、`ruff`，前端 lint／typecheck／test／format／build，文档链接和导出通过；8765 走查任务展开和加载更多，隐藏/删除/恢复在临时账本走查，证据写入仓库外 `workbench/spec-73-run-ownership-20261130/`。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 运行归属与自动采集 | OpenCode | `app/src/ecom_crawler/runtime/store.py`、`app/src/ecom_crawler/builds.py`、`app/src/ecom_crawler/web/app.py`、`app/tests/test_workbench.py`、`app/tests/test_builds.py`、`app/tests/test_feedback.py` | 运行状态机、清理层级、规则账本、批次指针语义 | — | AC-01、AC-02、AC-03、AC-09 | `app/tests/run.py api -q`、`build -q`、`ruff check app` | 测试输出 | IMPLEMENTED |
| T-02 任务运行列表 API | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_workbench.py` | 运行状态机、导出、清理 | T-01 | AC-04、AC-05 | `app/tests/run.py api -q` | 测试输出 | IMPLEMENTED |
| T-03 虚拟运行子行与隐藏/删除 | OpenCode | `app/frontend/src/features/workbench/WorkbenchPage.tsx`、新增 `app/frontend/src/features/workbench/WorkbenchTaskRuns.tsx`、`app/frontend/src/lib/api.ts`、`app/frontend/src/features/workbench/WorkbenchPage.test.tsx` | 运行详情页主体、树持久结构、清理层级 | T-02 | AC-06、AC-07、AC-09 | 前端 lint／typecheck／test／format／build | 测试与截图 | IMPLEMENTED |
| T-04 激活文案与清理入口 | OpenCode | `app/frontend/src/features/builds/BuildDetailPage.tsx`、`app/frontend/src/features/rules/RuleCandidateCard.tsx`、`app/frontend/src/features/workbench/WorkbenchCleanupDialog.tsx` 及对应测试 | 规则账本、构建流程、清理预览契约 | T-03 | AC-07、AC-08 | 前端测试 | 测试与截图 | IMPLEMENTED |
| T-05 文档同步 | OpenCode | `docs/73-任务运行归属与规则所有权设计.md`、`docs/specs/SPEC-73.md`、`docs/15-交接.md`、`docs/README.md`、`docs/specs/README.md`、`docs/49-任务树与最近任务工作台设计.md`、`docs/66-任务运行与规则版本模型设计.md` | 历史验收和归档 | T-01～T-04 | 现行文档口径一致，链接和导出通过 | `check_docs_links.py --require-tracked`、`check_examples.py`、导出 | 命令输出 | IMPLEMENTED |
| T-06 真实入口与临时账本走查 | OpenCode | 仅证据目录 | 真实账本写操作、真实站点采集 | T-03、T-04 | 8765 加载新构建，展开任务、加载更多、筛选和 390 走查；隐藏/删除/恢复在临时实例走查 | 浏览器走查 | `workbench/spec-73-run-ownership-20261130/` | VERIFIED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`docs/49-任务树与最近任务工作台设计.md`、`docs/66-任务运行与规则版本模型设计.md` 由协调者更新；本 spec 完成实现后回报状态、测试计数、8765 入口和证据路径，不在任务分支里自行改共享文件。

## 验证计划

- 后端：`python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q`、`build -q`；如改动 store 事务，再跑 `runtime -q` 或按影响补 `all -q`。`python -m uv run --project app --extra dev --frozen ruff check app`。
- 前端：`cd app/frontend` 后 `npm run lint`、`npm run typecheck`、`npm test`、`npm run format:check`、`npm run build`。
- 文档：`python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、`python scripts/export_docs.py`、`python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip`。
- 8765：展开一个有多个运行的任务，验证默认 10 条、加载更多、筛选、双击/单击、390 布局；隐藏后刷新确认仍在树中。删除和恢复在临时账本或临时实例执行，避免改写真实账本。

## 停止条件

- 需要改运行状态机、计数、清理层级、回收站保留期、导出白名单或规则账本：停下报告，另立切片。
- 需要在 `tasks` 表新增 `node_id` 列、迁移历史未分配运行或改变批次站点指针语义：停下确认，属于 P1。
- 自动采集无法确定任务归属、同一 `task_id` 映射到多个节点、或历史回收站记录无法恢复归属：保留现状并报告，不猜测。
- 同一失败重复两次、出现并行改动冲突或范围扩大：停下报告。
- 需要修改共享文件：停下报告，由协调者更新。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 设计文档“运行必须有任务归属”不变量 | `store.create_task_idempotent`、`_link_workbench_run` | `test_create_task_idempotent_links_run_to_workbench_task`、既有工作台启动测试 | 测试输出 | PASS |
| AC-02 | 设计文档接入构建与自动采集链路 | `BuildManager.start`、`builds.py` auto_collect、`start_workbench_task`、批次启动 | `test_workbench_onboarding_links_auto_collect_run` | 测试输出 | PASS |
| AC-03 | 设计文档反馈复跑链路 | `rerun_feedback`、`create_task_idempotent(node_id=...)` | `test_feedback_rerun_keeps_workbench_ownership`、既有批次复跑测试 | 测试输出 | PASS |
| AC-04 | 任务运行列表 API 契约 | `list_workbench_task_runs` | `test_task_runs_include_hidden_and_sample_runs` | `api` 240 项 | PASS |
| AC-05 | 树接口轻量计数约束 | `_workbench_tree_payload` | 同一 API 测试断言 `run_count`／`running_count` | `api` 240 项 | PASS |
| AC-06 | 目录树虚拟子行与交互约束 | `WorkbenchTaskRuns.tsx`、`WorkbenchPage.tsx` | `WorkbenchPage.test.tsx` 展开/收起用例 + 8765 1280／390 | 前端 361 项、截图 | PASS |
| AC-07 | 隐藏、清理、删除与回收站语义 | `WorkbenchTaskRuns.tsx`、`WorkbenchCleanupDialog` 入口 | `test_task_runs_include_hidden_and_sample_runs`、既有 `test_cleanup_run_trash_restore_keeps_results_and_feedback` | `api` 240 项 | PASS |
| AC-08 | 激活只改站点指针的事实 | `RuleCandidateCard.tsx` 确认文案 | `RuleCandidateCard.test.tsx` 新增激活文案用例 | 前端 361 项 | PASS |
| AC-09 | 现有路径不回归 | 全部改动 | 后端 `api`／`build`／`runtime`，前端全量，`ruff` | 命令输出 | PASS |
| AC-10 | 仓库门禁与 8765 走查 | 全部改动 | 文档检查、导出、8765 展开/链接/390；删除/恢复由既有后端测试覆盖 | 截图与命令输出 | PASS |

## 实施与验证

2026-11-30 完成 T-01：

- `TaskStore.create_task_idempotent()` 新增可选 `node_id`，在同一事务写 `workbench_task_runs`；新增 `get_workbench_run()` 供反馈复跑解析归属。
- `BuildManager.start()` 接受并持久化 `workbench_node_id`；自动采集把运行和任务映射写在同一事务，并在 `validation.auto_collect` 记录 `created`／`skipped` 及原因。
- 工作台接入构建和批次接入构建都传入任务节点；反馈复跑从原运行解析节点，有映射时新运行写回同一任务，无映射时保留旧批次路径。
- 新增测试：`test_create_task_idempotent_links_run_to_workbench_task`、`test_feedback_rerun_keeps_workbench_ownership`、`test_workbench_onboarding_links_auto_collect_run`。
- 验证：后端 `api` 239 项、`build` 165 项、`runtime` 115 项通过；`ruff check app` 通过。

2026-11-30 完成 T-02～T-06：

- 新增 `GET /api/workbench/tasks/{node_id}/runs`，支持 `limit`／`offset`／`state`／`kind`／`q`，返回 `total`、`has_more` 和运行摘要；隐藏运行仍包含在任务运行列表中。
- `/api/workbench/tree` 任务节点增加 `run_count` 和 `running_count`；不把完整运行数组塞进树接口。
- 新增 `WorkbenchTaskRuns` 虚拟子行：默认 10 条、加载更多、查看全部、状态/类型筛选、运行详情链接和清理入口；任务行展开/收起，最近运行隐藏不影响树。
- 构建候选激活确认文案改为“只切换站点规则指针；任务绑定不会自动更新”，并新增文案回归测试。
- 验证：后端 `api` 240 项、`build` 165 项、`runtime` 115 项和 `ruff` 通过；前端 361 项、lint、typecheck、format:check、build 通过；OpenAPI 快照已重新生成。
- 8765 已加载新构建，只读走查 `www.mylussocasa.co.uk` 展开 6 条运行、打开运行详情、1280／390 无页面级横向溢出；证据在仓库外 `workbench/spec-73-run-ownership-20261130/`。未在真实账本执行隐藏、删除或恢复；这些由既有清理/回收站测试覆盖。

## 验收记录

2026-11-30 项目方在 8765 验收通过：任务行展开虚拟运行子行、最近运行隐藏不影响任务树、运行详情链接、状态/类型筛选、1280／390 布局符合预期。验收基于后端 `api` 240 项、`build` 165 项、`runtime` 115 项和 `ruff`，前端 361 项、lint／typecheck／format／build，以及 8765 只读走查。真实账本未执行隐藏、删除或恢复；删除/恢复由既有清理/回收站测试覆盖。

## 变更记录

- 2026-11-30：创建 P0 spec；用户确认“任务自带规则、虚拟运行子行、旧规则随运行快照保留、先写文档再分阶段实现”。本切片只落运行归属和树展开，任务自带规则迁移留到 P1；状态 `draft`。
- 2026-11-30：用户确认直接进入 T-01；spec 转 `in-progress`，T-01 实现并完成后端分组验证，AC-01～AC-03 通过；T-02～T-06 待做。
- 2026-11-30：T-02～T-06 实现并完成自动验证；后端 `api` 240、`build` 165、`runtime` 115，前端 361 项和构建通过；8765 只读走查 1280／390。spec 转 `implemented`，等待用户验收。
- 2026-11-30：项目方在 8765 验收通过；spec 转 `verified`，P0 收口，任务自带规则迁移留到 P1。
