---
title: 实时状态刷新与轮询分层（切片二：轻量状态与构建摘要）
spec_id: SPEC-116B
document_type: spec
status: verified
owner: OpenCode
design: ../116-实时状态刷新与轮询分层设计.md
updated: 2026-12-05
---

# SPEC-116B：实时状态刷新与轮询分层（切片二）

> **状态（2026-12-05）**：已验收。本切片新增只读工作台状态接口和构建列表摘要，解决外部启动感知和重列表轮询；不改任务／构建状态机、采集执行器、规则或历史数据。工作台级 SSE 和构建列表页摘要留给后续。

## 目标

- 工作台打开时，通过 API、自动采集或其他标签页启动的任务或构建在约 2 秒内反映到任务树和最近运行的状态。
- 工作台任务详情的构建选择器只拉轻量摘要，不再反复拉 50 条完整构建对象。
- 任务树和最近运行的结构刷新从 5s／15s、3s／10s 放宽到 30s；状态由轻量接口覆盖。
- 构建详情和 Agent 对话仍使用完整构建对象，避免丢失验证、权限、token 和修复信息。

## 非目标

- 不引入工作台级 SSE；继续用轻量轮询验证需求。
- 不把构建列表页切到摘要：摘要暂时缺少可靠的自动修复轮次来源，先保留完整列表和 60 秒空闲刷新。
- 不改变任务／构建状态机、数据库表、采集执行器、规则、验证或历史数据。
- 不重写任务详情信息架构，不新增任务、运行或构建写接口。
- 不在本切片冻结 Agent 累计用时或新增验证耗时展示。

## 已确认决策

| 决策 | 采用方案 | 备选与代价 |
| --- | --- | --- |
| 状态通道 | `GET /api/workbench/state`，只返回任务节点的运行／构建状态 | 工作台 SSE：无需轮询，但范围更大；先验证轻量轮询 |
| 状态轮询 | 页面可见时 2 秒；隐藏时停止 | 空闲 30 秒：外部启动感知会退回到最多 30 秒，不满足目标 |
| 结构刷新 | 任务树、最近运行 30 秒；状态由轻量接口覆盖 | 保持 5s／15s：状态更快但请求量大，且仍可能慢半拍 |
| 构建摘要 | 工作台任务详情构建选择器用 `view=summary`；选中构建再拉完整对象 | 全部切摘要：会丢失验证样本、权限、token 和修复轮次 |
| 构建列表页 | 保持完整列表，空闲 60 秒 | 也切摘要：当前缺少可靠的 `repair_round` 来源，留后续 |
| 新对象检测 | 状态接口出现新 `task_id`／`build_id` 时触发一次树、最近运行或任务详情刷新 | 只合并状态：新运行可能没有名称、规则和运行类型 |

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 工作台状态接口 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_workbench.py`、`app/schemas/openapi.json` | 任务／构建状态机、数据库表、运行期 worker | 现有 `list_workbench_nodes`／`list_workbench_task_runs`／`list_builds` | `GET /api/workbench/state` 返回任务节点的 current_run、latest_sample_run、build 和 revision；只读、无目录节点、旧前端兼容 |
| T-02 构建摘要接口 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/src/ecom_crawler/web/app.py`、`app/tests/test_builds.py`、`app/tests/test_workbench.py`、`app/schemas/openapi.json` | 默认 `/api/builds` 完整响应、任务／构建状态机 | 现有 `BuildManager.describe` 状态逻辑 | `/api/builds?view=summary` 返回轻量字段；默认 `view=full` 不变；摘要状态与详情一致，尤其是 `VALIDATING` |
| T-03 前端类型、API 与合并助手 | OpenCode | `app/frontend/src/lib/api.ts`、`app/frontend/src/features/workbench/workbenchLive.ts`、对应测试 | 其他页面 API、构建详情 | T-01、T-02 | 状态类型、`getWorkbenchState`、`getBuildsSummary`、树／最近／任务详情合并和新对象检测可测 |
| T-04 工作台主页面 | OpenCode | `app/frontend/src/features/workbench/WorkbenchPage.tsx`、对应测试 | 任务创建、拖拽、清理、运行控制 | T-03 | 状态接口 2 秒可见轮询；树和最近运行 30 秒结构刷新；状态标签 2 秒内更新；新运行触发一次刷新 |
| T-05 工作台任务详情 | OpenCode | `app/frontend/src/features/workbench/WorkbenchTaskDetailPage.tsx`、对应测试 | 运行创建表单、任务编辑表单、后端接口 | T-03 | 构建选择器用摘要 2s 活跃／30s 空闲；选中构建拉完整对象供 Agent 对话；状态接口更新当前运行和构建状态；新构建触发一次刷新 |
| T-06 验证与文档 | OpenCode | 本 spec、`docs/specs/README.md`、`docs/116-实时状态刷新与轮询分层设计.md`、`docs/15-交接.md` | 历史验收、真实采集数据 | T-01～T-05 | 后端 `api`／`workbench`／`build` 分组、`ruff`、OpenAPI、前端全量、8765 走查和文档检查通过；未调用模型 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）由协调者更新。本切片不创建真实采集、不调用模型、不写业务数据。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | `GET /api/workbench/state` 只返回任务节点；每个节点包含 `node_id`、`parent_id`、`current_run`、`latest_sample_run`、`build` 和 `revision`；不返回名称、定义、限额、事件或目录节点。 |
| AC-02 | MUST | `current_run`、`latest_sample_run` 至少包含 `task_id`、`state`、`outcome`、`updated_at`；`build` 至少包含 `build_id`、`state`、`outcome`、`updated_at`；没有对象时为 `null`。 |
| AC-03 | MUST | 状态接口为只读；构建状态与 `BuildManager.describe` 一致，`VALIDATING` 不退回 `RUNNING`；无构建管理器时按账本状态返回。 |
| AC-04 | MUST | `GET /api/builds` 增加 `view=summary`，默认 `view=full` 行为、字段和排序不变；摘要包含列表和 Agent 对话头部需要的字段，但不含事件、完整验证、修复和待审批列表。 |
| AC-05 | MUST | 工作台主页面在可见时每 2 秒轮询状态接口；页面隐藏时停止；任务树和最近运行的结构刷新为 30 秒。 |
| AC-06 | MUST | 状态接口更新任务、构建、运行状态到树和最近运行缓存；出现新 `task_id` 或 `build_id` 时触发一次树、最近运行或任务详情刷新，不构造缺少名称和定义的对象。 |
| AC-07 | MUST | 工作台任务详情构建选择器使用摘要，活跃 2 秒、空闲 30 秒；选中构建仍通过完整 `/api/builds/{id}` 获取验证、权限、token 和修复信息；Agent 对话不因摘要缺字段而退化。 |
| AC-08 | MUST | 不改变任务／构建状态机、数据库表、采集执行器、规则或验证；不调用模型；不创建真实采集。 |
| AC-09 | MUST | 后端 `api`／`workbench`／`build` 目标分组、`ruff`、OpenAPI 快照、前端全量测试／lint／typecheck／format／build、文档检查和 8765 走查通过；默认完整构建列表和现有页面无回归。 |

## 验证

实际执行（2026-12-05）：

- 后端 `api` 分组 257 项、`build` 分组 196 项通过；`ruff` 通过；OpenAPI 快照已重生成，快照校验通过。
- 前端 88 个测试文件 546 项通过（`npm test -- --maxWorkers=2`）；lint、typecheck、format:check、build 通过。
- 8765 重启后走查：
  - `/api/workbench/state` 362 字节、14ms，只返回任务节点状态；`/api/workbench/tree` 1,897 字节。
  - `/api/builds?view=summary&limit=10` 7,593 字节，默认 `/api/builds?limit=10` 223,686 字节，约 29.5 倍差距。
  - 工作台主页面 8 秒抓包：状态接口 5 次（约 2 秒），任务树 1 次、最近运行 1 次，系统指标 2 次；控制台 0 项目错误。
  - 工作台任务详情 8 秒抓包：构建摘要 1 次，选中构建完整对象 1 次，状态接口约 2 秒；没有再拉 50 条完整构建列表，也没有 Agent 消息轮询；控制台 0 项目错误。
  - Agent 活动仍显示完整模型／会话信息、轮次和工具行；构建选择器显示“已结束 / succeeded”。
  - 390×844 工作台主页面 `scrollWidth=clientWidth=390`，无页面级横向溢出。
- 未创建真实运行或构建，未调用模型；外部启动的真实页面观察未执行，状态合并、新运行／构建检测由 `workbenchLive` 单元测试覆盖。
- 构建列表页仍使用完整 `/api/builds`，原因见非目标；摘要目前只用于工作台任务详情的构建选择器。

### AC 对应

| AC | 证据 | 状态 |
| --- | --- | --- |
| AC-01 | 状态接口 362 字节；`test_workbench_state_returns_task_live_state_without_structure` 断言无 name、definition、目录节点 | PASS |
| AC-02 | 同上测试覆盖 current_run、latest_sample_run、build 和 null | PASS |
| AC-03 | 状态接口复用 `BuildManager.summary`；`test_workbench_state...` 覆盖 VALIDATING；无管理器时按账本状态 | PASS |
| AC-04 | `test_builds_summary_view_is_slim_and_default_stays_full` 覆盖摘要字段、缺省完整列表和 29.5 倍体积差 | PASS |
| AC-05 | `useWorkbenchState` 2 秒可见轮询、后台停止；8765 8 秒抓包 5 次状态请求、树／最近各 1 次 | PASS |
| AC-06 | `workbenchLive.test.ts` 覆盖树、最近、任务详情合并和新 run／build 检测；8765 状态接口实测 | PASS（合成） |
| AC-07 | 任务详情抓包只拉 1 次摘要和 1 次完整选中构建；Agent 对话、轮次和模型信息正常 | PASS |
| AC-08 | 后端 `api` 257、`build` 196、`ruff`；仅新增只读接口和摘要分支；未调用模型 | PASS |
| AC-09 | 前端 546 项、lint、typecheck、format、build；后端目标分组和 OpenAPI；8765 1280／390 与控制台 | PASS |

## 风险与回滚

- 状态接口每 2 秒查询任务、构建和运行；如果节点或构建数量很大，需要后续增加 `node_id` 过滤或只返回活跃节点。首期用现有本地试点规模验证。
- 合并状态只更新已知字段，不覆盖名称、定义、规则和运行类型；新对象检测失败时最多等待 30 秒结构刷新，不会伪造对象。
- 摘要缺少完整验证和修复字段；选中构建必须走完整详情，避免 Agent 对话头部和验证证据退化。
- 回滚：移除状态轮询和摘要参数，恢复树／最近运行原有间隔和完整构建列表；不涉及数据库或接口迁移。
