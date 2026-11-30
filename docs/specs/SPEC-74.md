---
title: 数据清理组件与套餐
spec_id: SPEC-74
document_type: spec
status: verified
owner: OpenCode
updated: 2026-12-01
design_doc: ../74-数据清理组件与套餐设计.md
---

# SPEC-74 数据清理组件与套餐

## 用户结果

用户在清理弹窗默认只看到四个常用方式：只清过程数据、释放空间、删除运行记录、删除任务及全部数据。需要更细的清理时，再打开“更多清理方式”或“自定义清理项（高级）”；规则文件和构建工作区只在删除任务时作为可选附加项，默认保留。浏览器缓存、构建工作区、导出文件和商品流被标为空间重点，规则文件标为“关键但小”。

## 非目标

- 不改任务运行状态机、计数口径、目录树组织、规则激活门禁和导出格式。
- 不自动删除站点规则指针、共享规则版本或构建记录。
- 不按任务删除全局 `tasks.db`；账本压缩是独立维护动作。
- 不允许活跃运行或活跃构建靠确认绕过阻断。
- 不提供任意文件级递归选择；只实现设计文档列出的组件和子项。
- 不把数据清理、规则清理和构建工作区清理做成一个不可分割的事务。

## 约束与 Oracle

- 设计以[数据清理组件与套餐设计](../74-数据清理组件与套餐设计.md)为准；保留层、引用确认矩阵、目录子树和审计继续遵循[数据清理设计](../55-数据清理与规则变更设计.md)。
- 组件是后端唯一执行单位；四个常用方式是前端映射，服务端只接收 `components` 或兼容的旧 `level`。
- `run_record` 必须包含全部运行级组件；`task_config` 与任务树节点原子删除。
- 规则文件复用 `rule_cleanups` 的引用检查；构建工作区只允许已结束构建并写独立审计。
- 旧 `level` API 和现有测试继续可用；新旧结果必须一致。
- Oracle 是 API 契约、组件预览、文件系统、账本标记、审计和现有回归，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 任务、运行、目录和批量预览返回 `components`，每项包含 `id`、`scope`、`available`、`bytes`、`files`、`space_class`、`blockers`、`requires`、`deletes`、`keeps`；过程、结果、摘要、其他、关联、规则文件和构建工作区均可定位。 |
| AC-02 | MUST | 默认四个方式映射到固定组件集合；更多四个次级方式（只清采集结果、移出任务树、只解除关联、只清构建工作区）可用；自定义任意合法子集可用；`run_record` 缺失运行级组件时自动补齐或返回 409；`task_config` 与节点不能拆开。 |
| AC-03 | MUST | 过程、结果、摘要、其他组件只删除各自文件／行；`results.csv` 或 `results.records` 清理写 `results_cleared_at`，只删导出／诊断不写；摘要删除要求 `accept_summary_loss`；旧 `details`／`results` 请求结果与组件映射一致。 |
| AC-04 | MUST | 运行记录删除强制包含全部运行级组件；任务配置与运行记录组合为删除任务；反馈、分组关联、当前交付和续采确认按组件影响出现；活跃运行和活跃构建硬阻断。 |
| AC-05 | MUST | 构建工作区在“更多清理方式”中独立清理：仅单任务目标、仅已结束构建，活跃构建阻断；删除 `out/builds/<build_id>` 并写 `data_cleanups` 审计，构建记录和已激活规则文件保留。规则文件仍由「规则与修复」的 `rule_cleanups` 处理；数据清理弹窗只提示入口，不合并规则版本清理。 |
| AC-06 | MUST | 弹窗默认只显示四个常用方式、目标摘要和当前选择摘要；更多和自定义默认折叠；构建工作区入口在“更多清理方式”，规则文件只显示去「规则与修复」的提示；1280 和 390 宽度无页面级横向溢出，底部操作栏可见，复选框和单选项有可读名称。 |
| AC-07 | MUST | `data_cleanups` 记录 `components_json` 和 `preset`；`tasks` 记录 `cleared_components_json`；清理后运行详情显示组件级清理标记；审计不删除历史记录。 |
| AC-08 | MUST | 后端受影响测试、`ruff`、前端 `lint`／`typecheck`／`test`／`format:check`／`build`、文档链接和导出复核通过；8765 用户入口加载新构建并完成只读走查。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 组件模型与迁移 | OpenCode | `app/src/ecom_crawler/runtime/cleanup.py`、`runtime/store.py`、`runtime/models.py` 的组件分类、`cleared_components_json`、迁移和预览 | 任务状态机、计数口径、导出格式、旧 `/delete` 语义 | 设计文档 | AC-01、AC-07 的组件预览、标记和迁移回归通过 | `python -m uv run --project app --extra dev --frozen python app/tests/run.py api -k cleanup`、`ruff check app` | 仓库外证据目录 | IMPLEMENTED |
| T-02 组件执行与审计 | OpenCode | `app/src/ecom_crawler/web/app.py` 的预览／清理路由、请求校验、确认矩阵、`data_cleanups`；`app/tests/test_workbench.py` | 规则版本生命周期、任务状态机、前端 | T-01 | AC-02～AC-04、AC-07 的后端回归通过；旧 `level` 兼容 | 同上 | 同上 | IMPLEMENTED |
| T-03 默认与高级界面 | OpenCode | `app/frontend/src/lib/api.ts`、`features/workbench/WorkbenchCleanupDialog.tsx`、`WorkbenchCleanupDialog.test.tsx` | 其他页面、共享组件行为、后端契约 | T-01、T-02 | AC-02、AC-06 的界面和回归通过 | `cd app/frontend` 后 `npm run lint`、`npm run typecheck`、`npm test`、`npm run format:check`、`npm run build` | 仓库外证据目录 | IMPLEMENTED |
| T-04 构建工作区与规则入口 | OpenCode | 构建工作区预览和执行、`data_cleanups` 审计；规则文件保留「规则与修复」现有入口与提示 | 规则激活门禁、站点指针语义、构建验证门禁、规则生命周期 | T-02 | AC-05 的已结束构建清理、审计和规则入口提示通过 | 后端 `api`／`build` 受影响用例、`ruff`；前端组件回归 | `workbench/spec-74-cleanup-components-20261130/` | IMPLEMENTED |
| T-05 文档与用户入口 | OpenCode | `docs/74`、`docs/55`、`docs/49`、`docs/specs/SPEC-74.md`；共享文件由协调者更新 | 其他设计正文 | T-01～T-04 | 设计、入口、API 和状态一致；8765 走查 | `python scripts/check_docs_links.py --require-tracked`、`python scripts/export_docs.py`、`python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip`、8765 | 仓库外 `workbench/spec-74-cleanup-components-20261130/` | IMPLEMENTED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；完成实现后由负责人回报测试计数、8765 入口和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 设计“组件模型”“接口与数据” | `cleanup.py`、`store.py`、`web/app.py` | 组件预览回归 | `test_cleanup_components_preview_and_data_components` | PASS |
| AC-02 | 设计“默认交互”“套餐映射”“依赖与非法组合” | 前端弹窗、`web/app.py` | 套餐映射、依赖校验回归 | `test_cleanup_components_preview_and_data_components`、弹窗测试 | PASS |
| AC-03 | 设计“运行级文件组件”“标记与读模型” | `cleanup.py`、`store.py`、`web/app.py` | 文件、标记、结果有效性回归 | `test_cleanup_components_preview_and_data_components` | PASS |
| AC-04 | 设计“记录组件”“依赖与非法组合” | `web/app.py`、`store.py` | 运行／任务／反馈／分组回归 | `test_cleanup_component_feedback_and_batch_links`、`test_cleanup_delete_runs_keeps_task_node` | PASS |
| AC-05 | 设计“规则与构建的独立入口”“组件模型” | 构建工作区清理、`data_cleanups` 审计、规则入口提示 | 已结束构建清理、规则入口只读 | `test_cleanup_build_workspace_component` | PASS |
| AC-06 | 设计“默认交互”“响应式与可读性” | 前端弹窗 | 组件测试 + 8765 走查 | `real-8765-1280.png`、`real-8765-390.png` | PASS |
| AC-07 | 设计“审计”“标记与读模型” | `store.py`、`web/app.py` | 审计、标记、旧数据回填 | `test_cleanup_components_preview_and_data_components` | PASS |
| AC-08 | 仓库校验和用户入口要求 | 全部改动 | 后端、前端、文档、8765 | 测试计数与截图 | PASS |

## 停止条件

- 需要改变保留层、引用确认矩阵或站点规则生命周期语义：停下，更新设计并请用户确认。
- 需要删除或重建 `tasks.db` 文件、改动任务状态机或导出格式：停下报告。
- 需要把数据、规则、构建三步做成原子事务或需要新的跨步骤回滚机制：停下，先确认范围。
- 同一失败重复两次、并行改动冲突或范围扩大：停下报告。
- 真实站点或模型调用不在本 spec 的完成条件内；需要时另立 spec 并申请预算。

## 变更记录

- 2026-11-30：用户确认默认简单、按需详细的清理方向，以及规则文件／构建工作区作为删除任务的可选附加项；创建本 spec，状态 `draft`，等待设计确认后进入实现。
- 2026-11-30：组件模型、默认四个方式、高级自定义、构建工作区清理、旧 `level` 兼容、OpenAPI 快照和 8765 只读走查完成；后端 `api` 245 项、`build` 165 项、`ruff` 通过，前端 361 项及 lint／typecheck／format／build 通过；spec 状态改为 `implemented`，等待用户验收。
- 2026-12-01：项目方确认视为验收通过；状态改为 `verified`。验收不追溯补记此前未执行的真实删除、还原和彻底删除操作。
