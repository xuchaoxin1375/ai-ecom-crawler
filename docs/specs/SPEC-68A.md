---
title: 删除面板与回收站
spec_id: SPEC-68A
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-29
design_doc: ../68-批量清理与回收站设计.md
---

# SPEC-68A 删除面板与回收站

## 用户结果

操作者打开清理弹窗时，能按“清理数据（保留记录）”和“删除记录”两组理解每个动作：清理过程数据和采集结果仍然立即释放空间、不可还原；删除运行记录、移出任务树、删除任务及全部数据默认移入回收站，也可以选择彻底删除。回收站保留 7 天，可以从系统设置查看、还原、彻底删除和清空；规则版本删除放宽到无活跃引用的旧版本，并与同一个回收站和文案交互。

## 非目标

- 不做最近运行批量清理和任务树选择模式；它们属于 [SPEC-68B](SPEC-68B.md)。
- 不做跨站点规则版本维护列表和批量规则删除。
- 不做存储概览页、按大小排序、后台索引或回收站异步清除队列；第一版同步清除并报告结果。
- 不提供“清空全部数据”入口；不把清理过程数据、清理采集结果改成可还原。
- 不恢复删除时解除的分组关联、构建与反馈关联、最近列表隐藏状态。
- 不改任务状态机、计数口径、导出白名单、`/tasks` 路由、`tasks` 表和 `task_id`。

## 前置与现状

- 现有清理弹窗和四档任务、三档运行见[数据清理设计](../55-数据清理与规则变更设计.md#分级清理与保留层级2026-11-29)和[任务树设计](../49-任务树与最近任务工作台设计.md#清理数据对话框2026-11-29-增补)。
- 当前删除同步物理删除文件，`data_cleanups` 和 `rule_cleanups` 只有审计；没有回收站、tombstone 或隔离目录。
- 规则版本清理只允许 `candidate`／`rejected`，激活审计是硬阻断；见 `_rule_cleanup_blockers` 和 `purge_rule_version`。
- 详细设计、状态图和接口草案见[批量清理、回收站与规则版本删除设计](../68-批量清理与回收站设计.md)。

## 已确认

- 回收站只覆盖删除记录类；清理过程数据和清理采集结果不进回收站。
- 删除记录默认移入回收站，彻底删除是同一层的第二个处理方式。
- 回收站默认保留 7 天，超过容量阈值提示，不自动按容量删除。
- 规则版本删除放宽到 `candidate`、`rejected`、`superseded`、`retired`，激活审计降为警告。
- 第一版采用同步文件操作，不引入异步清除队列。

## 约束与 Oracle

- 过程数据（日志、请求、工作项、进度、浏览器缓存和临时文件）在删除记录时立即清理，不进入回收站；结果、运行摘要和配置进入回收站。
- 回收站使用快照 + 隔离目录，不给 `tasks`／`workbench_task_defs` 加热表软删除；正常读路径不感知回收站。
- 文件移动失败不改账本；账本删除失败把文件移回并清理回收站条目；部分成功必须报告残留。
- `request_id` 幂等；同一请求重复提交返回同一审计。
- 规则版本删除必须先通过状态、文件哈希和引用检查；当前生效版本、被任务／定义／反馈／活跃构建／批次站点／子版本引用的版本仍阻断。
- 回收站中的对象不出现在最近运行、任务树、导出和统计里。
- Oracle 是后端账本和文件的可观察状态、API 契约、前端组件测试、8765 走查和截图，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 清理弹窗分成“清理数据（保留记录）”和“删除记录”两组；每组显示保留内容、删除内容、预计释放空间、可还原性；分类占用显示过程数据、采集结果、运行摘要和其他；删除层级显示“移入回收站／彻底删除”，默认回收站。 |
| AC-02 | MUST | 删除运行记录、删除任务及全部数据、移出任务树都能移入回收站；回收站列出类型、名称、删除时间、保留至、占用和状态；还原恢复配置、结果、运行摘要和反馈；彻底删除立即释放并移除条目。 |
| AC-03 | MUST | 删除记录时过程数据立即释放，不进入 `_trash`；还原后的运行显示“过程数据已清理”，结果和运行摘要可读；回收站占用和立即释放字节在界面和审计里分别记录。 |
| AC-04 | MUST | 规则版本列表和候选卡都能打开删除版本弹窗；`superseded`／`retired` 无活跃引用时可移入回收站或彻底删除；`active`、被任务／定义／反馈／活跃构建／批次站点／子版本引用的版本阻断；激活审计只警告。 |
| AC-05 | MUST | 系统设置「数据与路径」显示回收站占用、项目数、最近到期和入口；回收站页支持筛选、还原、彻底删除、清空；保留天数和容量阈值可保存；到期条目后台清除并写审计。 |
| AC-06 | MUST | 同一 `request_id` 重试返回同一结果；还原遇到名称冲突、父目录缺失、文件缺失或账本 ID 占用时给出可读原因；备份恢复后启动检查缺失文件、孤儿目录和未完成条目。 |
| AC-07 | MUST | 后端受影响分组和 `ruff`、前端 `lint`／`typecheck`／`test`／`format`／`build`、OpenAPI 快照、文档链接和导出复核通过；8765 加载新构建并走查单运行、任务、移出任务树和规则版本的移入／还原／彻底删除；1280 和 390 宽度无页面级横向溢出。 |

## 实现与验证

- 后端：`trash_items` 表、快照/还原/清除、过程数据隔离、回收站审计、启动恢复和孤儿目录隔离；单目标 `disposition`、规则版本政策放宽和回收站接口已接入。`api` 分组 231 项通过，`ruff check app` 通过。
- 前端：删除面板两组结构、分类占用、移入回收站/彻底删除、回收站页（桌面表格 + 390 卡片）、系统设置入口、规则版本删除弹窗和规则抽屉入口；全量 339 项、`lint`、`typecheck`、本切片 `format`、`build` 通过。
- 8766 临时实例走查：任务删除移入回收站、回收站列表、还原、规则版本删除弹窗、1280/390 布局和页面级无横向溢出；截图和说明在仓库外 `workbench/spec-68a-trash-20261130/`。
- 8765 用户入口已重启加载本切片并只读走查：回收站页、真实运行清理弹窗、分类占用和“移入回收站／彻底删除”可见；未在真实账本执行删除或还原。
- AC-06 的启动恢复覆盖 `PREPARING` 条目和孤儿 `_trash` 目录；备份恢复后缺失文件的条目在还原时拒绝或降级为“只还原账本”，见 `test_workbench` 的回收站测试。

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 回收站账本与文件隔离 | OpenCode | `app/src/ecom_crawler/runtime/store.py` 的 `trash_items`、快照、还原、清除、审计列；`app/src/ecom_crawler/runtime/trash.py`（文件隔离与清理）；`app/tests/test_workbench.py` | 任务状态机、规则账本、导出、批次语义 | 设计确认 | AC-02、AC-03、AC-06 的后端回归通过 | `python -m uv run --project app --extra dev --frozen python -m unittest app.tests.test_workbench -v`、`ruff check app` | 仓库外证据目录 | IMPLEMENTED |
| T-02 删除面板与清理 API | OpenCode | `app/src/ecom_crawler/web/app.py` 的清理路由、预检和审计；`app/tests/test_workbench.py`；`app/frontend/src/features/workbench/WorkbenchCleanupDialog.tsx` 及测试；`app/frontend/src/lib/api.ts` | 其他页面与共享组件行为、运行详情入口 | T-01 | AC-01、AC-02、AC-03 的前后端回归通过 | 后端 `workbench` 分组、前端 `npm test` | 仓库外证据目录 | IMPLEMENTED |
| T-03 回收站页面与设置 | OpenCode | `app/frontend/src/features/settings/TrashPage.tsx` 及测试、`SystemSettingsPage.tsx` 及测试、`app/frontend/src/app/router.tsx`、`AppShell.tsx`、`app/src/ecom_crawler/web/app.py` 的回收站路由与设置、`app/tests/test_workbench.py` | 其他设置卡片行为、任务页 | T-01、T-02 | AC-05、AC-06 的界面和回归通过 | 前端测试、8765 走查 | 仓库外证据目录 | IMPLEMENTED |
| T-04 规则版本删除 | OpenCode | `app/src/ecom_crawler/runtime/store.py` 的规则引用和清理；`app/src/ecom_crawler/web/app.py` 的规则清理路由；`app/frontend/src/features/rules/RuleVersionCleanupDialog.tsx`、`RuleCandidateCard.tsx`、`features/workbench/WorkbenchRuleDrawer.tsx` 及测试；`app/tests/test_rule_lifecycle.py` | 站点激活、回滚、构建状态机、规则文件写入 | T-01 | AC-04 的后端和界面回归通过 | `python -m unittest app.tests.test_rule_lifecycle -v`、前端测试 | 仓库外证据目录 | IMPLEMENTED |
| T-05 校验与交付 | OpenCode | `docs/68`、`docs/49`、`docs/55`、本 spec；共享文件由协调者更新 | 其他设计正文 | T-01～T-04 | AC-07 通过；8765 走查和证据落盘 | 全部校验命令、8765 走查 | `workbench/spec-68a-trash-20261129/` | IMPLEMENTED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；完成实现后由负责人回报测试计数、8765 入口和证据路径。

## 停止条件

- 需要给 `tasks`／`workbench_task_defs` 加热表软删除，或改变现有清理层级语义：停下，更新设计并请用户确认。
- 需要改动 SPEC-68B 的批量选择或批量接口：停下，留给 68B。
- 需要恢复分组关联、构建与反馈关联或隐藏状态：停下，当前明确不恢复。
- 需要异步清除队列、存储概览页或规则版本批量删除：停下，列为后置。
- 同一失败重复两次、并行改动冲突或范围扩大：停下报告，不覆盖。

## 变更记录

- 2026-11-29：用户确认删除面板两组结构、回收站只覆盖删除记录类、默认 7 天与容量提示、规则版本放宽到无活跃引用的旧版本、先做 68A；创建并开始实现。
- 2026-11-30：回收站账本、快照/还原/清除、启动恢复、删除面板、回收站页、规则版本删除和测试完成；`api` 231 项、ruff、前端 339 项和 lint/typecheck/format/build 通过；8766 临时实例走查并留证；8765 已重启加载新构建并只读走查真实运行清理弹窗。
- 2026-11-30：项目方在 8765 验收通过；spec 状态改为 verified。真实账本未执行删除、还原或彻底删除，破坏性路径由临时账本和回归测试覆盖。
