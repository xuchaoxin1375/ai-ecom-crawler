---
title: Agent 运行记录整页重排与批量管理
spec_id: SPEC-72
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-30
design_doc: ../72-Agent运行记录与批量管理设计.md
---

# SPEC-72 Agent 运行记录整页重排与批量管理

## 用户结果

`/tasks` 从“运行记录”改为“Agent 运行记录”，并按 Cloudflare 列表页基线重排：页头、指标、筛选工具栏、单行表格、分页和底部批量条。用户可以在当前页勾选运行，批量暂停、继续、取消，或打开现有清理弹窗清理数据／删除运行；部分成功、跳过和失败逐项可见。

## 非目标

- 不改路由 `/tasks`、运行详情 `/tasks/{task_id}`、查询参数名和运行状态机。
- 不改任务详情、构建详情、工作台底部面板、规则抽屉和运行详情。
- 不合并构建 Agent 活动与运行记录。
- 不做批量导出、批量归档、全选全部匹配、跨页选择和虚拟列表。
- 不改清理层级、回收站保留期、计数口径和导出白名单。
- 不改共享文件 `docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md`；由协调者在本切片完成后统一更新。

## 约束与 Oracle

- 页面名称统一为“Agent 运行记录”；技术文档中“运行记录 = 一次执行”的定义和路由保留。
- 表格复用 `DataTable`、`useTablePreferences`、`TableDisplayOptions`、`TableViewToggle`、`useRowSelection`、`BulkActionBar`；批量清理复用 `WorkbenchCleanupDialog`；确认框复用 `ConfirmBatchActionDialog`。
- 桌面表头 40px，行目标 40–44px；6 个数据列 + 选择列 + 操作列；表体无垂直网格线；选择列粘左、操作列粘右。
- 选择范围为当前页；查询条件、排序或分页变化后清空选择；批量条不出现隐藏选择计数。
- 批量暂停可执行 `QUEUED`／`RUNNING`，继续可执行 `PAUSED`，取消可执行 `DRAFT`／`QUEUED`／`RUNNING`／`PAUSING`／`PAUSED`；取消必须二次确认。
- 批量控制逐项返回结果；成功项只更新当前缓存行，不整表重拉；失败项保留选择。
- 搜索 `q` 走服务端，匹配站点键、站点 ID、运行编号和规则 ID 的子串；分页和总数随搜索变化。
- 1280 和 390 为首要对照，390 无页面级横向溢出；控制台 0 错误。
- Oracle 是现有前端测试、后端 API 测试、真实 8765 入口和可观察 DOM，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 导航、移动导航、文档标题、面包屑、页面标题、返回列表标签和空态显示“Agent 运行记录”；`/tasks` 路由和 `?state=&type=&site=&q=&archived=&offset=&sort=&order=` 参数仍可用。 |
| AC-02 | MUST | 桌面页为页头、指标、筛选工具栏、表卡、分页；筛选卡片与表卡标题不再重复；工具栏控件 36px，宽屏和 1024／768 下按顺序折行。 |
| AC-03 | MUST | 表格为 40px 表头、40–44px 单行行高、6 个数据列 + 选择列 + 操作列；表体无垂直网格线；选择列粘左、操作列粘右；1280 下不产生表格横向滚动。 |
| AC-04 | MUST | 表头全选只作用于当前页并支持 indeterminate；勾选行显示底部批量条和已选数量；查询、排序或分页变化后选择清空。 |
| AC-05 | MUST | 批量条提供暂停／继续／取消／清理数据；不可执行动作禁用并说明原因；标签显示可执行数量；执行时冻结选择快照。 |
| AC-06 | MUST | 批量暂停／继续／取消调用 `POST /api/tasks/batch/control`；逐项成功、跳过、失败计数可见；成功行只更新状态字段，失败项保留选择；取消先弹确认框。 |
| AC-07 | MUST | 批量清理打开 `WorkbenchCleanupDialog`，`target.kind === "runs"`；清理过程数据、清理采集结果、删除运行三档按现有规则可用；完成后清空选择并刷新列表。 |
| AC-08 | MUST | `GET /api/tasks?q=...` 在服务端匹配站点键、站点 ID、运行编号和规则 ID 子串；返回的 `total` 和分页随搜索变化；空 `q` 不改变结果。 |
| AC-09 | MUST | 390 下表格切摘要卡片，保留选择、操作、排序、显示选项和分页；页面无横向溢出，控制台 0 错误。 |
| AC-10 | MUST | 前端 `lint`、`typecheck`、`test`、`format:check`、`build` 通过；后端 `api` 分组和 `ruff` 通过；文档链接和导出通过。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 批量控制与服务端搜索 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_web.py`、`app/frontend/src/lib/api.ts` | 运行状态机、清理层级、导出 | 无 | `batch/control` 逐项结果、`q` 搜索和参数校验覆盖 | `app/tests/run.py api`、`ruff` | 仓库外 `workbench/spec-72-agent-runs-20261130/` | VERIFIED |
| T-02 页面重排、命名与批量 UI | OpenCode | `app/frontend/src/features/tasks/TasksPage.tsx`、`app/frontend/src/features/tasks/TasksPage.test.tsx`、`app/frontend/src/app/AppShell.tsx`、`app/frontend/src/app/NotFoundPage.tsx`、`app/frontend/src/lib/listReturn.test.tsx` | 运行详情、工作台、构建详情 | T-01 | 六列单行表格、选择、批量条、清理弹窗、命名和 390 卡片 | `npm run lint`、`typecheck`、`test`、`format:check`、`build` | 同上 | VERIFIED |
| T-03 文档同步 | OpenCode | `docs/72-Agent运行记录与批量管理设计.md`、`docs/specs/SPEC-72.md`、`docs/术语表.md`、`docs/27-开发与运行时概念行话说明.md`、`docs/49-任务树与最近任务工作台设计.md`、`docs/55-数据清理与规则变更设计.md` | 历史验收和归档 | T-02 | 现行文档的导航和术语一致，设计／spec 可检索 | `check_docs_links.py --require-tracked`、`check_examples.py`、导出 | 同上 | VERIFIED |
| T-04 真实入口验收 | OpenCode | 仅证据目录 | 业务代码 | T-02 | 8765 加载新构建，1280／390 走查选择、批量条、清理弹窗和搜索；确认框由组件测试覆盖 | 浏览器走查 | 同上 | VERIFIED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；本 spec 完成后回报状态、测试计数、8765 入口和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 设计文档命名决策 | `AppShell.tsx`、`TasksPage.tsx`、`NotFoundPage.tsx` | 组件测试 + 8765 走查 | `agent-runs-1280-v4.png` | PASS |
| AC-02 | 设计文档页面结构 | `TasksPage.tsx` | 组件测试 + 视口量测 | `agent-runs-1280-v4.png` | PASS |
| AC-03 | Cloudflare 表格基线 | `TasksPage.tsx`、`DataTable.tsx` | DOM 量测 + 走查 | 表头 40px、行 41px、表格宽 951px 无横滚 | PASS |
| AC-04 | 设计文档选择范围 | `TasksPage.tsx`、`useRowSelection.ts` | 组件测试 | `TasksPage.test.tsx` | PASS |
| AC-05 | 设计文档可执行范围 | `TasksPage.tsx`、`BulkActionBar.tsx` | 组件测试 | `TasksPage.test.tsx` | PASS |
| AC-06 | 设计文档批量控制契约 | `app.py`、`api.ts`、`TasksPage.tsx` | API 测试 + 组件测试 | `test_web.py`、`TasksPage.test.tsx` | PASS |
| AC-07 | 设计文档批量清理 | `TasksPage.tsx`、`WorkbenchCleanupDialog.tsx` | 组件测试 + 只读走查 | `agent-runs-cleanup-1280.png` | PASS |
| AC-08 | 服务端搜索口径 | `app.py`、`api.ts` | API 测试 + 只读走查 | `test_web.py`、`q=greentradingxxl` | PASS |
| AC-09 | 响应式与可访问性 | `TasksPage.tsx`、`DataTable.tsx` | 390 走查 + 控制台 | `agent-runs-390-selected.png` | PASS |
| AC-10 | 仓库门禁 | 全部改动 | 前端与文档命令 | 后端 `api` 237 项、前端 359 项、lint／typecheck／format／build／ruff | PASS |

## 停止条件

- 需要改运行状态机、清理层级、导出或回收站规则：停下报告。
- 需要改运行详情、任务详情、构建详情或工作台：停下，另立切片。
- 需要跨页选择、全选全部匹配或批量导出：停下，确认后再扩范围。
- 同一失败重复两次、出现并行改动冲突或范围扩大：停下报告。
- 需要修改共享文件：停下报告，由协调者更新。

## 变更记录

- 2026-11-30：创建；用户确认按“Agent 运行记录 + 批量清理／删除 + 批量取消／暂停／继续 + 整页 Cloudflare 风格”推进。
- 2026-11-30：实现和自动验证完成；后端新增批量控制和 `q` 搜索，前端完成命名、整页重排、选择与批量条；`api` 237 项、前端 359 项、lint／typecheck／format／build 和 `ruff` 通过。8765 只读走查 1280／390，未在真实账本执行暂停、取消、清理或删除；确认框由组件测试覆盖。spec 状态 `implemented`，等待用户界面验收。
- 2026-11-30：项目方在 8765 验收通过；提交 `8547442` 已推送，CI `app` 与 `docs` 均 success。spec 状态 `verified`。
