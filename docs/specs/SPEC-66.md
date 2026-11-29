---
title: 任务独立、版本可见性与单任务导出
spec_id: SPEC-66
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-29
design_doc: ../66-任务运行与规则版本模型设计.md
---

# SPEC-66 任务独立、版本可见性与单任务导出

## 用户结果

同一网站可以创建多个独立任务，每个任务保留自己的规则版本、采集模式和限额；创建同站任务时系统提示已有任务，但用户确认后仍可创建。

任务树能直接看出每个任务绑定的是哪个规则版本、站点当前生效版本是什么，以及任务是否落后、最近结果是否基于旧规则。样本运行不再成为任务的当前运行，也不会改写批次当前任务和交付指针。

用户可以从任务右键或任务详情导出“任务结果”，默认取当前交付运行；没有交付时取最近一次终态生产运行。运行菜单继续导出单次运行，两者不再混用。

用户可以打开规则版本列表，看到该规则的全部版本和状态，选择某个版本更新任务，并直接新建运行。旧运行和旧结果不会被覆盖；需要删除旧数据时，在新运行成功后对旧运行显式清理。

## 非目标

- 不把双击任务改为任务详情页；完整任务详情、运行历史和目录导出放在 P1。
- 不改变批次启动按站点生效规则选版的逻辑；批次解耦、旧任务配置物化和试采转正式放在 P1。
- 不实现目录导出、跨任务合并表、导出筛选和批量更新任务版本。
- 不引入 `follow_active`／`pinned` 绑定模式；任务固定版本，站点指针只做默认值和过期参考。
- 不提供“把旧运行原地改成新规则”或“清空旧运行复用同一运行”的能力；换规则必须新建运行。
- 不删除、合并或自动迁移已有重复任务；需要清理时另立切片。
- 不改变任务状态机、计数口径、规则版本账本、构建验证门禁和批次交付指针语义。
- 不实现真实站点采集、真实模型调用或新的构建能力。

## 已确认与假设

- 用户在 2026-11-29 确认[任务运行与规则版本模型设计](../66-任务运行与规则版本模型设计.md)的“任务独立模型”作为实现基线。
- P0 只做任务独立、版本可见性、样本隔离、单任务导出和文档同步；批次解耦与目录导出按设计页 P1/P2 推进。
- 现有任务继续固定规则版本；站点激活新版本不自动改任务，只显示落后标记。
- 现有重复节点保留；本切片不强制合并，也不阻止用户继续创建。
- 样本运行通过 `tasks.input_json.sample_url` 识别；P0 不新增 `run_kind` 列，先派生读模型。
- 现有批次任务仍按当前批次启动逻辑运行；P0 只增加样本指针保护，不调整 `start_batch` 的选版和限额覆盖，P1 再改。

## 约束与 Oracle

- 同站创建冲突只能作为“可确认提示”，不能继续作为硬阻断；用户显式确认后必须创建成功，两个任务互不覆盖。
- 同站提示的判定至少覆盖规范化域名和市场；不同入口、不同规则版本仍提示，但不阻止。
- 树接口的 `current_run` 只取最近一次生产运行；样本运行单独返回，不能出现在 `current_run` 或目录运行计数中。
- 新建样本运行不得更新 `batch_sites.task_id` 和 `delivery_task_id`；已有样本指针由读模型解释，不做破坏性改写。
- 任务导出必须可核对到具体运行：优先当前交付运行，否则最近终态生产运行；样本运行不能作为任务结果导出。
- 任务导出沿用现有数据文件 allowlist 和 `export.json` 机制，不新增第二套文件格式。
- Oracle 是 API 响应、账本中的任务和运行记录、前端可观察状态、ZIP 文件与清单、定向测试和真实 8765 入口，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 已有同站任务时，创建接口返回可确认的冲突和候选任务；带 `allow_duplicate=true` 再提交返回 201，两个任务节点同时存在，规则版本、模式、限额和运行历史互不覆盖。不同入口/市场/任务类型不会被误判为同一任务。 |
| AC-02 | MUST | `GET /api/workbench/tree` 的每个任务返回任务绑定版本、站点生效版本、`needs_update`、`result_stale` 和 `latest_sample_run`；批量读取站点规则，无逐节点 N+1。树行显示版本徽标和落后/旧规则标记，底部详情能同时看到任务版本与站点版本。 |
| AC-03 | MUST | 新建样本运行后，任务 `current_run` 仍是最近一次生产运行；`latest_sample_run` 指向样本；样本不进入目录运行计数。样本启动不更新 `batch_sites.task_id` 和 `delivery_task_id`；已有指向样本的批次记录在任务树、任务导出和批次启动的“已开始”判断中按生产运行解释，不改写用户数据。 |
| AC-04 | MUST | `GET /api/workbench/tasks/{node_id}/export` 按“当前交付运行 → 最近终态生产运行 → 显式 `run_id`”解析；样本运行不能作为任务结果；`partial=true` 只在没有终态生产运行时导出当前运行并标记 `PARTIAL`；ZIP 含 `export.json`，写明任务、节点、选用运行、规则版本、有效性和选择原因。 |
| AC-05 | MUST | 任务右键和任务详情提供“导出任务结果”，运行菜单仍为“导出本次运行”；两者文案、目标和结果可区分。没有可导出结果时返回可读错误并保留原页面状态。 |
| AC-06 | MUST | `docs/49`、`docs/65`、`docs/66`、ADR 0034、规格索引和交接页口径一致：任务独立、任务固定版本、批次只做创建/导出分组、样本不占当前运行、单任务导出与运行导出的边界清楚。 |
| AC-07 | MUST | 后端受影响分组、`ruff`、前端 lint／typecheck／test／format／build、文档链接和导出通过；8765 加载新构建并走查创建提示、树版本徽标、样本隔离、任务导出和规则版本列表；证据写入仓库外 `workbench/spec-66-task-independent-20261129/`。 |
| AC-08 | MUST | 规则与修复抽屉列出该 `rule_id` 的全部版本，显示版本号、状态、创建/激活时间、当前任务/站点生效标记和构建链接；active/superseded 可“使用此版本”，candidate 可“激活并设为任务”，rejected/retired 不提供更新动作；只读服务禁用写操作。 |
| AC-09 | MUST | 更新任务版本前显示确认，说明站点指针是否切换、历史运行不会改写；确认后任务绑定更新，下一次运行使用新版本；提供“新建运行”入口，已有未结束运行时禁用并说明原因。 |
| AC-10 | MUST | 运行详情的“规则版本”入口和旧规则提示能打开工作台的规则版本抽屉，并选中对应任务；旧运行仍保留，界面明确提示删除旧数据需在新运行成功后显式清理，不提供原地覆盖。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 同站多任务创建 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_workbench.py`、`app/schemas/openapi.json` | 批次导入/归组逻辑、任务状态机、规则账本 | — | 冲突返回候选；`allow_duplicate=true` 创建成功；同站两任务独立 | `api -k Workbench` | 测试 | VERIFIED |
| T-02 树版本与样本读模型 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/src/ecom_crawler/runtime/store.py`、`app/tests/test_workbench.py` | 批次启动选版、目录导出、任务详情路由 | T-01 | 树字段、批量站点版本、样本隔离、目录计数、批次启动样本保护和指针保护通过 | `api -k Workbench` | 测试 | VERIFIED |
| T-03 单任务导出 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_workbench.py`、`app/tests/test_web.py` | 批次 ZIP、结果文件 allowlist、批次交付指针 | T-02 | 交付优先、终态兜底、显式运行、partial、样本拒绝和 `export.json` 通过 | `api -k Workbench`、`api -k Export` | 测试 | VERIFIED |
| T-04 前端树/对话框/导出入口 | OpenCode | `app/frontend/src/features/workbench/WorkbenchPage.tsx`、`WorkbenchTaskDialog.tsx`、`WorkbenchPage.test.tsx`、`WorkbenchTaskDialog.test.tsx`（可新建）、`app/frontend/src/lib/api.ts` | 其他页面、共享组件行为、后端契约 | T-01～T-03 | 创建提示、版本徽标、落后标记、样本隔离展示、任务导出入口通过 | `npm run lint`、`typecheck`、`test`、`format:check`、`build` | 测试和截图 | VERIFIED |
| T-05 文档同步 | OpenCode | `docs/49-任务树与最近任务工作台设计.md`、`docs/65-采集中规则失效与重写链路设计.md`、`docs/66-任务运行与规则版本模型设计.md`、`docs/adr/0034-任务运行与规则版本模型.md` | 其他设计正文、共享索引由协调者更新 | T-01～T-04 | 任务独立、批次边界、单任务导出和样本隔离口径一致 | 文档链接与导出 | 文档 | VERIFIED |
| T-06 8765 走查与证据 | OpenCode | 仅证据目录 | 业务代码、真实账本写操作 | T-01～T-04 | 8765 加载新构建；创建提示、树徽标、样本隔离、任务导出走查；截图和命令记录 | 浏览器走查 + API 读回 | `workbench/spec-66-task-independent-20261129/` | VERIFIED |
| T-07 规则版本列表与换版链路 | OpenCode | `app/frontend/src/features/workbench/WorkbenchRuleDrawer.tsx`、`WorkbenchRuleDrawer.test.tsx`、`app/frontend/src/features/tasks/TaskDetailPage.tsx`、`app/frontend/src/features/workbench/WorkbenchPage.tsx`、`app/frontend/src/lib/api.ts` | 后端规则账本、一运行一规则版本、自动清理 | T-02 | 全部版本可见；更新任务、激活候选、新建运行和旧数据说明通过 | `npm run lint`、`typecheck`、`test`、`format:check`、`build` | 测试和截图 | VERIFIED |
| T-08 版本列表 8765 走查 | OpenCode | 仅证据目录 | 业务代码、真实账本写操作 | T-07 | 运行详情入口打开抽屉；版本列表显示 active/superseded；不执行真实换版 | 浏览器走查 | `workbench/spec-66-task-independent-20261129/` | VERIFIED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新。本 spec 完成后由负责人回报状态、测试计数、8765 入口和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 任务独立、创建提示不阻断 | `web/app.py` | `test_duplicate_site_requires_confirmation` | `api -k Workbench` 65 项 | PASS |
| AC-02 | 树读模型和批量站点版本 | `web/app.py` | `test_tree_exposes_task_and_active_rule_versions`；前端树字段测试 | `api -k Workbench`、前端 306 项 | PASS |
| AC-03 | 样本不占当前生产运行 | `web/app.py`、`runtime/store.py` | `test_sample_run_is_not_current_and_does_not_link_batch`、sample-only 导出 | 同上 | PASS |
| AC-04 | 任务导出运行解析 | `web/app.py` | 交付优先、终态兜底、显式运行、partial、样本拒绝 | `api -k Workbench` 和真实 8765 ZIP | PASS |
| AC-05 | 任务导出与运行导出口径 | 前端任务菜单/详情 | 前端定向回归 + 8765 菜单/详情走查 | 截图和 DOM 文本 | PASS |
| AC-06 | 文档口径一致 | 文档改动 | 链接检查、导出和人工核对 | 129 文件、1784 链接 | PASS |
| AC-07 | 仓库质量门禁和真实入口 | 全部改动 | 后端 API 189 项、all 710 项、ruff、前端 306 项和构建、文档检查、8765 | 命令输出和证据 | PASS |
| AC-08 | 完整规则版本列表 | `WorkbenchRuleDrawer.tsx` | `lists all rule versions...`、现有候选/更新回归 | 前端测试 | PASS |
| AC-09 | 更新任务并新建运行 | `WorkbenchRuleDrawer.tsx` | 版本确认、PATCH、新建运行按钮和旧运行说明 | 前端测试 + 8765 | PASS |
| AC-10 | 运行详情到版本抽屉 | `TaskDetailPage.tsx`、`WorkbenchPage.tsx` | 运行详情入口/旧规则提示 + 8765 走查 | 截图和 DOM | PASS |

## 实现与验证

2026-11-29 完成 P0：

- 后端同站创建改为可确认冲突：无 `allow_duplicate` 时返回候选任务，带 `allow_duplicate=true` 创建成功；同一站点多个任务可并存。
- 树接口增加 `active_rule_version`、`needs_update`、`result_stale` 和 `latest_sample_run`；`current_run` 只取最近生产运行，样本不再进入目录运行计数。
- 样本启动通过 `link_batch=False` 不更新 `batch_sites.task_id`／`delivery_task_id`；正式批次启动把样本指针按“待正式采集”处理。
- 新增 `GET /api/workbench/tasks/{node_id}/export`：交付运行优先、最近终态生产兜底、显式 `run_id`、`partial` 和样本拒绝；ZIP 的 `export.json` 增加节点、任务名、选择原因和请求运行。
- 前端树行改为名称行 + 版本/状态行，显示任务版本、`有更新` 和 `旧结果`；任务对话框增加同站候选提示和“仍然创建”；任务菜单/详情增加“导出任务结果”，运行入口改为“导出本次运行”。
- 任务导出使用 fetch 下载而不是直接跳转；没有生产运行时显示错误 toast 并保留工作台页面；成功时显示“任务结果已开始下载”。
- 规则与修复抽屉新增完整版本列表：显示 active／candidate／superseded 等状态、当前任务/站点生效标记和构建链接；支持“使用此版本”“激活并设为任务”并带确认。
- 更新后提供“新建运行”按钮；旧运行不改写，界面说明需要删除旧数据时在新运行成功后显式清理。
- 运行详情头部和旧规则提示提供“规则版本”入口，通过 `?node=&rule=1` 打开工作台并选中任务、打开抽屉。
- OpenAPI 快照已重新生成。
- 后端 API 分组 189 项、Workbench 66 项、`all` 710 项（348 + 362）和 `ruff` 通过；前端 306 项、lint、typecheck、format、build 通过；文档链接和导出复核通过。
- 8765 已加载新构建：My Lusso Casa 的 `current_run` 为完整运行 `web-a32c3e077315`，`latest_sample_run` 为样本 `web-87fed63b0cc9`；任务导出 `selection=delivery`，`export.json` 标 `STALE_RULE`；树行显示 `v2026.11.29-1` 和“旧结果”；新建同站任务显示候选确认。
- 8765 运行详情“规则版本”入口打开工作台抽屉：显示 2 个版本（11.29 active/当前任务、11.28 superseded），提供“新建运行”“使用此版本”和构建链接；未执行真实换版或新运行。截图和 API 记录在仓库外 `workbench/spec-66-task-independent-20261129/`。
- 未覆盖：批次启动按任务绑定、目录导出、任务详情路由、规则自动匹配和 P1/P2 其他项。这些按设计页后续切片推进。

## 验收记录

2026-11-29 项目方在 8765 验收通过：同站多任务创建提示、树版本可见性、样本隔离、单任务导出，以及从运行详情打开的规则版本列表、更新任务确认、新建运行入口和旧运行清理说明符合预期。验收未在真实账本执行换版或新建运行；规则版本列表和入口已走查，实际换版由前端测试覆盖。证据在仓库外 `workbench/spec-66-task-independent-20261129/`。

## 停止条件

- 需要改批次启动选版、旧任务配置物化、试采转正式或目录导出：停下，按设计页 P1/P2 另立 spec。
- 需要删除、合并或批量改写已有任务/批次指针：停下报告，不在 P0 做破坏性迁移。
- 需要改任务状态机、计数口径、规则账本、结果文件 allowlist 或构建验证：停下报告。
- 需要真实站点采集、真实模型调用或新的构建能力：不在本 spec 完成条件内。
- 同一失败重复两次、前后端并行改动冲突或测试账本被污染：停下报告。

## 变更记录

- 2026-11-29：创建。按已确认的任务独立模型拆出 P0：同站多任务创建提示、树版本可见性、样本隔离、单任务导出和文档同步；批次解耦与目录导出留到 P1。
- 2026-11-29：用户确认 P0 范围并进入实现。
- 2026-11-29：实现和自动验证完成；spec 状态 `implemented`，等待用户验收。批次启动解耦、目录导出和任务详情路由未纳入本切片。
- 2026-11-29：用户指出“看到结果基于旧规则后，如何查看全部版本并换版”不清晰；补 P0.1：规则版本列表、更新任务、新建运行、旧数据说明和运行详情入口。旧运行仍不覆盖。
- 2026-11-29：用户在 8765 走查后验收通过；spec 状态改为 `verified`。未在真实账本执行换版或新运行，版本列表入口和确认链路由前端测试覆盖。
