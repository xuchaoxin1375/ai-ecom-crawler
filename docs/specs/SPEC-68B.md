---
title: 批量清理与任务树选择
spec_id: SPEC-68B
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-29
design_doc: ../68-批量清理与回收站设计.md
---

# SPEC-68B 批量清理与任务树选择

## 用户结果

操作者可以在最近运行列表一次选择多个运行，也可以在任务树进入选择模式、跨目录选择任务节点，打开同一个聚合清理弹窗。弹窗按所选全部对象可执行判定层级，列出阻断项并支持排除；一次操作对应一个请求编号和一条审计，完成后逐项显示已处理、被跳过和文件残留。

## 非目标

- 不改变 SPEC-68A 的回收站、删除面板语义和规则版本删除政策。
- 不做跨站点规则版本批量清理、批次级回收站或存储概览页。
- 不把任务树选择模式扩展到移动、隐藏、导出或规则操作。
- 不做跨页隐式全选；全选只对当前筛选已加载的列表生效。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 最近运行批量条提供“清理所选…”，复用复选框和表头全选；切换筛选或 scope 清空选择；显示已选数量。 |
| AC-02 | MUST | 任务树“选择”模式显示复选框、目录子树选择、部分选中 indeterminate、全选当前筛选；拖拽和右键菜单在选择模式禁用；退出后恢复原交互。 |
| AC-03 | MUST | 批量弹窗聚合任务数、运行数、分类占用和阻断项；层级按全部可执行判定；“排除阻断项”只保留可执行对象。 |
| AC-04 | MUST | 批量删除复用 68A 的移入回收站／彻底删除；一次请求一个审计；逐项显示成功、跳过和残留。 |
| AC-05 | MUST | 后端批量接口、前端测试、lint／typecheck／format／build、8765 走查和 390 宽度通过。 |

## 实现与验证

- 后端新增 `POST /api/tasks/batch/cleanup-preview|cleanup` 和 `POST /api/workbench/batch/cleanup-preview|cleanup`；聚合预检、全部可执行才可用、批量移入回收站/彻底删除、单次审计和逐项结果已接入。
- 前端最近运行批量条新增“清理所选…”，任务树新增“选择”模式、子树选择、全选当前列表和批量清理入口；共用同一个清理弹窗。
- `api` 234 项通过，`ruff` 通过；前端 344 项、`lint`、`typecheck`、本切片 `format`、`build` 通过。
- 8765 真实入口只读走查：2 个运行批量弹窗、任务树 5 个任务批量弹窗、分类占用、阻断项和 390 布局；未确认删除。
- 证据在仓库外 `workbench/spec-68b-batch-20261130/`。

## 任务与边界

| 任务 | 负责人 | 允许修改 | 依赖 | 完成判据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| T-01 批量后端 | OpenCode | `runtime/store.py`、`web/app.py`、`app/tests/test_workbench.py` | SPEC-68A | 批量预检／清理回归通过 | IMPLEMENTED |
| T-02 最近运行批量 | OpenCode | `WorkbenchPage.tsx`、`WorkbenchCleanupDialog.tsx`、`lib/api.ts` 及测试 | T-01 | 最近运行批量走查通过 | IMPLEMENTED |
| T-03 任务树选择 | OpenCode | `WorkbenchPage.tsx`、`WorkbenchContextMenu.tsx` 及测试 | T-01 | 选择模式和批量走查通过 | IMPLEMENTED |
| T-04 校验与交付 | OpenCode | 设计文档、spec、共享文件由协调者更新 | T-01～T-03 | 全部校验和 8765 走查 | IMPLEMENTED |

## 变更记录

- 2026-11-29：用户确认批量范围包含最近运行和任务树；先做 SPEC-68A，本 spec 保持 draft。
- 2026-11-30：批量预检、批量执行、最近运行批量条、任务树选择模式和弹窗完成；`api` 234 项、前端 344 项通过；8765 只读走查并留证。
- 2026-11-30：项目方在 8765 验收通过；spec 状态改为 verified。真实账本未执行批量删除、还原或彻底删除。
