---
title: 实时状态刷新与轮询分层（切片一）
spec_id: SPEC-116
document_type: spec
status: verified
owner: OpenCode
design: ../116-实时状态刷新与轮询分层设计.md
updated: 2026-12-05
---

# SPEC-116：实时状态刷新与轮询分层（切片一）

> **状态（2026-12-05）**：已验收。本切片只改前端刷新策略、构建阶段展示和视觉证据部分态；不新增后端接口，不改任务／构建状态机、采集执行器、规则或历史数据。轻量状态接口、构建摘要和工作台级 SSE 留给切片二和切片三。

## 目标

让工作台任务详情和构建详情在 Agent 收尾、构建终态和视觉证据变化时更快显示正确状态；同时把不敏感的查询降频，把终态和隐藏页面的轮询停下来。

本切片重点：

- 构建列表在活跃时 2 秒刷新，空闲时保持 10 秒；不再固定 10 秒。
- Agent 对话头部和输入框识别 `VALIDATING`，显示“验证中／Agent 已完成，正在验证”，不再显示“实时”。
- 构建 SSE `end` 到达后立即失效当前构建和构建列表，不等下一次轮询。
- 视觉证据在图片已出现但 `baseline.json`／`compare.md` 未齐时显示“部分”，图片先展示。
- 系统信息、健康、设置、运行分析、发现路径、items、CSV、样本对比和反馈复跑按矩阵降频。

## 非目标

- 不新增 `/api/workbench/state`、`GET /api/builds?view=summary` 或工作台级 SSE；这些属于切片二／三。
- 不修改后端、数据库、OpenAPI、任务／构建状态机、验证流程、规则或采集执行器。
- 不调整工作台任务树和最近列表的空闲间隔；在切片二轻量状态接口就绪前，避免放大外部启动的感知延迟。
- 不改变 Agent 时间线的业务内容、工具展开、图片接口或模型调用。
- 不冻结 Agent 累计用时，也不新增主机验证用时；留给切片三评估。
- 不重写历史构建／运行数据，不给旧记录补造阶段。

## 已确认决策

| 决策 | 采用方案 | 备选与代价 |
| --- | --- | --- |
| 阶段来源 | 复用后端已有 `VALIDATING`，前端只改展示和输入框理由 | 新增 `agent_finished` 状态：改状态机和数据库，收益低 |
| 终态失效 | SSE `end` 后立即 refetch 当前对象和列表 | 只靠 2 秒轮询：终态仍会慢半拍 |
| 证据部分态 | 首期用 `items.length > 0` 且 `status=missing` 推导“部分” | 先加后端字段：契约更准，但本切片范围变大 |
| 空闲构建列表 | 保持 10 秒，不直接放宽到 30 秒 | 按设计目标放宽到 30 秒：外部启动感知会变差，等切片二 |
| 不敏感查询 | 系统信息／健康／设置 60 秒；分析 10 秒；发现 15 秒；items／CSV／样本／反馈复跑 5 秒 | 统一调小：请求量上升且不能解决语义问题 |

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 阶段展示与输入理由 | OpenCode | `app/frontend/src/features/activity/AgentConversationNext.tsx`、`app/frontend/src/features/builds/BuildDetailPage.tsx`、`app/frontend/src/features/workbench/WorkbenchTaskDetailPage.tsx`、对应测试 | 后端状态机、`BuildStatus` 字段、API | 现有 `VALIDATING` | `VALIDATING` 显示“验证中”；Agent 头部不再显示“实时”；输入框理由正确 |
| T-02 条件刷新与 SSE 终态失效 | OpenCode | `app/frontend/src/features/workbench/WorkbenchTaskDetailPage.tsx`、`app/frontend/src/features/builds/BuildDetailPage.tsx`、`app/frontend/src/features/builds/BuildsPage.tsx`、`app/frontend/src/features/tasks/TaskDetailPage.tsx`、`app/frontend/src/features/tasks/analysis/useRunAnalysis.ts`、`app/frontend/src/features/tasks/analysis/DiscoveryPath.tsx`、`app/frontend/src/features/tasks/TaskItemsSection.tsx`、`app/frontend/src/features/workbench/useRealtimeProductList.ts`、`app/frontend/src/features/sites/TaskCsvPreview.tsx`、`app/frontend/src/features/workbench/WorkbenchRunConfigPanel.tsx`、`app/frontend/src/features/workbench/WorkbenchRuleDrawer.tsx`、`app/frontend/src/features/tasks/FeedbackPanel.tsx`、`app/frontend/src/app/AppShell.tsx`、`app/frontend/src/lib/systemInfo.ts`、`app/frontend/src/features/settings/SettingsLayout.tsx`、对应测试 | 工作台任务树／最近列表空闲间隔、运行日志可配置刷新、后端接口 | T-01 | 活跃构建列表 2 秒；空闲 10 秒；终态和隐藏页面停止；不敏感查询按目标间隔 |
| T-03 视觉证据部分态 | OpenCode | `app/frontend/src/features/activity/BuildVisualEvidence.tsx`、对应测试 | `visual_evidence.status` 验证语义、后端证据扫描 | 现有 `items`、`status`、`missing` | 图片已出现、清单未齐时显示“部分”并展示图片；`blocked` 优先 |
| T-04 验证与文档 | OpenCode | 本 spec、`docs/specs/README.md`、`docs/116-实时状态刷新与轮询分层设计.md`、`docs/15-交接.md` | 历史验收、真实采集数据、OpenAPI | T-01～T-03 | 前端测试／lint／typecheck／format／build、8765 走查、文档检查通过；未调用模型 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）由协调者更新。本切片不创建真实采集、不调用模型、不写业务数据。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 工作台任务详情构建列表有活跃构建时 2 秒刷新，无活跃构建时 10 秒刷新；页面隐藏时不轮询；不再固定 10 秒。 |
| AC-02 | MUST | 构建详情和工作台任务详情的构建 SSE 收到 `end` 后立即失效当前构建和构建列表，终态不等待下一次轮询。 |
| AC-03 | MUST | `VALIDATING` 在 Agent 对话头部显示“验证中”，不显示“实时”；输入框理由为“Agent 已完成，主机验证中；结束后可继续”；工作台构建选择器和状态行显示“验证中”，不显示原始状态码。 |
| AC-04 | MUST | 视觉证据有图片但 `status=missing` 时显示“部分”，展示已有图片并列出待补清单；`status=complete` 显示“完整”；`status=blocked` 优先显示阻断。 |
| AC-05 | MUST | 运行详情在 SSE 连接时 30 秒校准，断线 3 秒回退；运行分析 10 秒；发现路径 15 秒；items、CSV、样本对比和反馈复跑 5 秒；运行配置 10 秒；系统信息、健康、设置 60 秒；构建列表页空闲 60 秒。 |
| AC-06 | MUST | 终态页面、CSV 终态、历史详情和导出不因本切片新增轮询；页面隐藏时上述查询不后台轮询。 |
| AC-07 | MUST | 不新增后端接口、数据库字段或 OpenAPI 变化；不调用模型；不创建真实采集；不修改任务、构建、规则或验证数据。 |
| AC-08 | MUST | 前端全量测试、lint、typecheck、format:check、build 通过；文档链接、示例、导出与复核通过；8765 现有构建走查无控制台项目错误，1280／390 无页面级横向溢出。 |
| AC-09 | MUST | 非 `VALIDATING` 状态行为不变：`RUNNING` 仍显示实时／构建中，`FINISHED`／`CANCELLED` 仍显示已结束／已取消；经典版时间线不受影响。 |

## 验证

实际执行（2026-12-05，前端目录 `app/frontend`）：

- 目标测试：4 个文件 67 项通过（`AgentConversationNext.test.tsx`、`BuildVisualEvidence.test.tsx`、`BuildDetailPage.test.tsx`、`WorkbenchTaskDetailPage.test.tsx`）。
- 前端全量：87 个文件 541 项通过（`npm test -- --maxWorkers=2`）；lint、typecheck、format:check、build 通过。
- 8765 走查：用现有 `build-skatepro.es-cd928d94b6d5` 打开 `/workbench/tasks/n-ff444e03c9a6?view=agent`，构建选择器和状态行显示“已结束 / succeeded”，Agent 头部“已结束”，视觉证据“完整”；390×844 无页面级横向溢出，控制台 0 项目错误。
- 8765 空闲抓包 12 秒：`/api/builds?site_key=skatepro.es&limit=50` 约每 10 秒 1 次，共 2 次；没有 Agent 消息轮询；`/api/system/metrics` 仍按 5 秒采样（本切片未改该指标）。
- 未在 8765 观察到真实 `VALIDATING` 窗口和“部分”证据：当前账本没有活跃构建，现有构建的视觉证据均为完整或零图片；这两项由组件测试覆盖，留到下一次真实构建观察。
- 未调用模型、未创建真实采集；未修改后端、数据库或 OpenAPI。
- 文档：`check_docs_links.py --require-tracked` 238 个文件 2614 条链接通过；`check_examples.py` 通过；`export_docs.py` 导出 248 个文件，`--check` 复核通过。

### AC 对应

| AC | 证据 | 状态 |
| --- | --- | --- |
| AC-01 | 构建列表查询改为活跃 2 秒、空闲 10 秒；12 秒空闲抓包 2 次请求；活跃 2 秒窗口待下一次真实构建观察 | PASS（空闲）／待观察（活跃） |
| AC-02 | `BuildDetailPage` SSE `end` 后失效 `build` 和 `builds`；新增组件测试 `refreshes the build as soon as the SSE stream ends`；工作台任务详情同样在 `stream.ended` 后 refetch | PASS |
| AC-03 | `AgentConversationNext` 新增 VALIDATING 测试；`BuildDetailPage` 新增验证中与输入理由测试；`WorkbenchTaskDetailPage` 新增选择器和输入理由测试；8765 已验证终态本地化 | PASS（组件）／待观察（真实 VALIDATING） |
| AC-04 | `BuildVisualEvidence` 新增“部分”测试；8765 验证“完整”；`blocked` 原有测试保留 | PASS（组件）／待观察（真实部分态） |
| AC-05 | 目标间隔已写入查询；全量测试和 8765 抓包通过；活跃窗口未逐一实测 | PASS（代码）／待观察（部分活跃窗口） |
| AC-06 | 终态查询保持 false 或不再新增轮询；React Query 默认后台不轮询；代码检查通过 | PASS（代码） |
| AC-07 | 仅改前端、文档和 spec；`git diff` 无后端、数据库、OpenAPI 变化；未调用模型 | PASS |
| AC-08 | 前端全量 541 项、lint、typecheck、format、build；8765 1280／390 与控制台检查；文档链接、示例、导出与复核通过 | PASS |
| AC-09 | `AgentConversationNext` 新增 RUNNING 仍显示“实时”测试；原有 FINISHED／CANCELLED 测试通过 | PASS |

## 风险与回滚

- `VALIDATING` 文案只改前端；如果后端某条路径仍返回 `RUNNING`，界面不会误报终态，只是仍显示构建中。
- 视觉证据“部分”是前端推导，和后端 `status` 可能短暂不一致；`complete` 和 `blocked` 仍以后端为准。
- 构建列表活跃间隔 2 秒可能增加请求；只在有活跃构建时生效，空闲保持 10 秒，页面隐藏停止。
- 回滚：恢复固定 10 秒和原标签逻辑、移除 SSE `end` 失效和部分态推导；不涉及数据库或接口迁移。
