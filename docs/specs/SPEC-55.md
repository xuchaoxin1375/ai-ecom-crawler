---
title: 目录子树分级清理
spec_id: SPEC-55
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-29
design_doc: ../55-数据清理与规则变更设计.md
---

# SPEC-55 目录子树分级清理

## 用户结果

用户在任务树中右键目录，可以打开同一个“清理数据”弹窗，对目录和嵌套目录下的全部任务做统一预检和四档清理：清理过程数据、清理采集结果、删除任务保留运行记录、删除任务及全部数据。目录本身保留；删除任务需要输入目录名称；任一目标任务被阻断时整档不可用，不跳过阻断任务。

## 非目标

- 不做批次级永久删除、最近运行多选批量清理、tombstone／异步文件回收和保留策略。
- 不删除目录节点，不自动解散空目录；需要调整组织关系时继续使用“解散目录”。
- 不做“跳过阻断任务”或“只清理选中的部分任务”。
- 不改任务状态机、计数口径、`/tasks` 路由、`tasks` 表和 `task_id` 字段。
- 不改旧 `POST /api/workbench/nodes/{node_id}/delete` 的任务节点兼容语义。

## 约束与 Oracle

- 设计以[数据清理设计](../55-数据清理与规则变更设计.md#目录子树清理2026-11-29-增补)为准；目录级四档复用任务级的保留层和引用矩阵。
- 目录级预检按全部目标任务可执行判定；阻断信息必须能定位到任务、运行或构建。
- 审计 `target_type=group`，`target_id` 是目录节点，`task_ids` 是子树全部运行；`request_id` 幂等。
- 文件在账本前删除；文件残留时保留账本并写 `PARTIAL`，不把部分删除写成成功。
- Oracle 是 API 契约、账本和文件的可观察状态、现有回归测试，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | `GET /api/workbench/nodes/{group}/cleanup-preview` 返回 `target_type=group`、`node_ids`、`task_count`、带 `node_id`／`node_name` 的 `runs`，并聚合文件大小、反馈、批次关联、活跃构建和四档 `levels`；嵌套目录中的任务全部纳入。 |
| AC-02 | MUST | 任一任务有未结束运行时四档 `available=false`，阻断信息指出任务和运行编号；有活跃构建引用反馈时 `results` 和 `delete_task` 阻断。 |
| AC-03 | MUST | `POST .../cleanup` 的 `details`／`results` 对子树全部运行删除对应文件和写入清理标记，保留 `task-result.json` 运行摘要；审计 `target_type=group`。 |
| AC-04 | MUST | `remove_task` 删除子树全部任务节点和配置，保留运行、结果和反馈，目录保留；`delete_task` 删除任务、运行、结果和过程数据，目录保留；两者都要求 `confirm_name` 等于目录名称。 |
| AC-05 | MUST | 同一 `request_id` 重试返回 `duplicate`；文件残留写 `PARTIAL` 且不改账本；空目录所有方式不可用并提示“目录下没有任务”。 |
| AC-06 | MUST | 目录右键显示“清理数据…”，目录下没有任务时隐藏；弹窗显示目录名称、任务数、运行数、总占用和回收空间拆分；1280 和 390 宽度无页面级横向溢出。 |
| AC-07 | MUST | 后端受影响测试和 `ruff`、前端 `lint`／`typecheck`／`format`／`test`／`build`、文档链接和导出复核通过；8765 用户入口加载新构建。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 目录预检与清理 | OpenCode | `app/src/ecom_crawler/runtime/store.py` 的目录预览、子树删除和清理标记；`app/src/ecom_crawler/web/app.py` 的节点清理路由与审计；`app/tests/test_workbench.py` | 任务状态机、规则账本、批次导出、旧 `/delete` 语义 | 无 | AC-01～AC-05 的后端回归通过 | `python -m uv run --project app --extra dev --frozen python -m unittest app.tests.test_workbench -v`、`ruff check app` | 仓库外证据目录 | VERIFIED |
| T-02 目录入口与弹窗 | OpenCode | `app/frontend/src/lib/api.ts`、`app/frontend/src/features/workbench/WorkbenchCleanupDialog.tsx`、`WorkbenchCleanupDialog.test.tsx`、`WorkbenchPage.tsx`、`WorkbenchPage.test.tsx` | 其他页面与共享组件行为、运行详情入口 | T-01 | AC-06 的界面和回归通过 | `npm run lint`、`npm run typecheck`、`npm test`、`npm run format:check`、`npm run build` | 仓库外证据目录 | VERIFIED |
| T-03 文档同步 | OpenCode | `docs/55-数据清理与规则变更设计.md`、`docs/49-任务树与最近任务工作台设计.md`、`docs/specs/SPEC-55.md`；共享文件由协调者更新 | 其他设计正文 | T-01、T-02 | 设计、入口、API 和状态一致 | `python scripts/check_docs_links.py --require-tracked`、`python scripts/export_docs.py` | 同 T-01 | VERIFIED |
| T-04 真实入口验证 | OpenCode | 仅证据目录 | 业务代码 | T-01、T-02 | 8765 走查目录菜单、弹窗、预检和只读预览；1280／390 截图 | 浏览器走查 | `workbench/group-cleanup-20261129/` | VERIFIED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；完成实现后由负责人回报测试计数、8765 入口和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 设计“范围与语义”“数据与接口” | `store.py`、`web/app.py` | 后端目录预检回归 | `test_cleanup_group_preview_aggregates_nested_tasks` | PASS |
| AC-02 | 任务级引用矩阵和全档阻断约束 | `store.py`、`web/app.py` | 运行中／活跃构建回归 | `test_cleanup_group_blocks_when_any_run_is_active` | PASS |
| AC-03 | 保留层定义 | `store.py`、`web/app.py` | 过程数据／结果清理回归 | `test_cleanup_group_details_and_results_cover_all_runs` | PASS |
| AC-04 | 四档语义与目录保留 | `store.py`、`web/app.py` | 只删任务／全部删除回归 | `test_cleanup_group_remove_task_keeps_runs_and_group`、`test_cleanup_group_delete_task_purges_subtree_and_references` | PASS |
| AC-05 | 幂等、残留和空目录约束 | `store.py`、`web/app.py` | 重复请求、残留、空目录回归 | `test_cleanup_group_empty_has_no_available_level`、`test_cleanup_group_reports_partial_when_files_remain` | PASS |
| AC-06 | 交互链路与响应式要求 | 前端弹窗、工作台和 API 类型 | 组件回归 + 8765 走查 | `group-cleanup-1280.png`、`group-cleanup-390.png` | PASS |
| AC-07 | 仓库校验和用户入口要求 | 全部改动 | 后端、前端、文档命令 | 后端全量 696 项、`ruff`；前端 294 项与 lint／typecheck／format／build；文档 120 个文件／1707 条链接与导出复核 | PASS |

## 停止条件

- 需要改变目录保留语义、允许跳过阻断任务或新增数据库表：停下，更新设计并请用户确认。
- 需要修改共享文件或其他切片路径：停下报告，不覆盖。
- 同一失败重复两次、并行改动冲突或范围扩大：停下报告。
- 真实站点或模型调用不在本 spec 的完成条件内；需要时另立 spec 并申请预算。

## 变更记录

- 2026-11-29：用户确认目录子树清理范围和默认语义（目录保留、全部可执行才可确认、删除输入目录名、`remove_task` 保留运行），创建并开始实现。
- 2026-11-29：后端目录预检、四档清理、子树事务删除和审计完成；前端目录菜单、弹窗和类型接入完成。后端全量 696 项、`ruff` 通过；前端 294 项、lint／typecheck／format／build 通过；8765 只读走查 1280／390 并留证。spec 状态 `implemented`，等待用户最终界面验收。
- 2026-11-29：用户按 8765 入口和截图验收通过；spec 状态改为 `verified`，证据保留在仓库外 `workbench/group-cleanup-20261129/`。
