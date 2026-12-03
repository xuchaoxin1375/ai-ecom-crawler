---
title: 任务树运行子行移除与跨模式续采禁用
spec_id: SPEC-92
document_type: spec
status: verified
owner: OpenCode
design: ../92-任务树与运行模式边界设计.md
updated: 2026-12-03
---

# SPEC-92：任务树运行子行移除与跨模式续采禁用

## 目标

按已确认的任务树与试采转正式边界，完成一个不改数据库结构的信息架构收敛切片：

- 任务树只保留目录和任务，不再在任务下展开运行子行。
- 任务详情继续作为当前、历史和样本运行的完整入口；全局运行列表保持不变。
- 跨模式的试采运行不再显示可执行的“续采”入口；服务端拒绝跨模式原地续采，并提示新建正式运行。
- 任务模式切换只影响后续新建运行；存在活跃运行时给出明确提示，不静默改写当前运行。
- 运行删除继续使用现有分层语义，不改变隐藏、清理、回收站和彻底删除行为。

## 非目标

- 不把任务、规则、运行改成数据库层的一对一，不新增 `task:run` 字段或表。
- 不改变任务状态机、worker 调度、规则快照、运行计数和导出逻辑。
- 不实现“试采运行原地转为正式并继续”的写接口。
- 不新增右侧运行区的按任务过滤；任务详情承担任务范围的运行入口，右侧继续显示跨任务最近运行。
- 不删除或改写已有运行、规则、构建、反馈和删除套餐数据。
- 不把规则版本、构建或反馈放进任务树。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 规格与索引 | OpenCode | `docs/specs/SPEC-92.md`、`docs/specs/README.md`、`docs/92-任务树与运行模式边界设计.md`、`docs/15-交接.md` | 其他历史设计、ADR 正文 | 无 | 规格状态、AC、任务边界和设计链接可查；共享文件由协调者更新 |
| T-02 任务树移除运行子行 | OpenCode | `app/frontend/src/features/workbench/WorkbenchPage.tsx`、`app/frontend/src/features/workbench/WorkbenchTaskRuns.tsx`、`app/frontend/src/features/workbench/WorkbenchPage.test.tsx`、`app/frontend/src/lib/api.ts` | 任务详情、全局运行列表、后端运行接口 | T-01 | 任务行不再有展开运行按钮和运行子行；任务状态、模式和运行数仍可见；双击或菜单仍能进入任务详情 |
| T-03 跨模式续采禁用 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_workbench.py`、`app/tests/test_run_config.py`、`app/frontend/src/features/workbench/WorkbenchPage.tsx`、`app/frontend/src/features/workbench/WorkbenchRunConfigPanel.tsx`、`app/frontend/src/features/tasks/TaskNextActions.tsx`、`app/frontend/src/lib/api.ts`、对应前端测试 | 运行状态机、规则加载、预算续采的同模式语义 | T-01 | 运行模式与任务定义模式不一致时，读模型不再给出可续采状态；`PATCH .../config` 的 `continue` 返回 409 并说明新建运行；前端不显示可执行“续采”，运行详情给出原因 |
| T-04 模式切换提示 | OpenCode | `app/frontend/src/features/workbench/WorkbenchTaskDialog.tsx`、`app/frontend/src/features/workbench/WorkbenchPage.tsx`、对应前端测试 | 任务更新接口、批量转正式的写入语义 | T-01 | 单任务编辑和批量转为正式时，存在非终态试采运行会显示“当前运行仍按试采完成”；不自动转换、不阻止保存 |
| T-05 测试与文档 | OpenCode | 本 spec、`docs/15-交接.md`、`docs/specs/README.md`、相关前端测试 | 历史验收、真实运行数据 | T-02～T-04 | 后端 `api` 分组和 `ruff`、前端全量测试／lint／typecheck／format／build、文档链接和导出通过；8765 走查记录 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）由协调者更新。本切片不创建真实运行、不调用模型、不修改真实采集数据。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 任务树中任务节点不再显示“展开／收起运行”按钮，也不再渲染运行子行；任务行仍显示当前状态、模式和运行数量或等价摘要。 |
| AC-02 | MUST | 双击任务或使用任务菜单仍进入任务详情；任务详情继续显示当前运行、历史运行和样本运行；从最近运行隐藏的运行仍可在任务详情找到；全局运行列表不受影响。 |
| AC-03 | MUST | 当运行入队模式与任务当前定义模式不一致时，运行配置、任务详情、任务树摘要和最近运行都不再把该运行标记为可续采；前端不显示可执行的“续采此运行”，并给出“正式采集请新建运行”的原因。 |
| AC-04 | MUST | 直接调用 `PATCH /api/workbench/runs/{task_id}/config` 且 `action=continue` 时，跨模式运行返回 409 `TASK_NOT_CONTINUABLE`，不修改运行状态、限额和输入；同模式预算续采保持原行为。 |
| AC-05 | MUST | 单任务编辑切换试采／正式、批量“转为正式采集”时，如果所选任务存在非终态试采运行，界面显示当前运行仍按试采完成的提示；保存后当前运行的模式、限额和规则快照不变。 |
| AC-06 | MUST | 任务与运行仍为一对多，同一时刻最多一个非终态运行；不新增数据库迁移，不改变运行删除、回收站、清理过程数据和清理采集结果的行为。 |
| AC-07 | MUST | 后端 `api` 分组和 `ruff`、前端全量测试／lint／typecheck／format／build、文档链接和导出通过；8765 在 1280 和 390 宽度下走查任务树、任务详情、运行配置和删除弹窗，无页面级横向溢出、控制台无项目错误。 |

## 验证

后端：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
```

前端：

```powershell
cd app/frontend
npm test
npm run lint
npm run typecheck
npm run format:check
npm run build
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/check_examples.py
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

真实入口：

- 8765 打开 `http://127.0.0.1:8765/workbench`，确认任务树没有运行子行，任务行仍显示状态和运行数；双击任务进入任务详情，确认当前／历史运行仍可查看。
- 使用已有跨模式试采运行或临时账本 fixture，确认运行列表和任务详情不再提供可执行“续采”，运行配置显示新建正式运行的原因。
- 切换任务模式时，在存在活跃试采运行的场景确认提示出现；确认当前运行状态、模式和限额未被改写。
- 390 宽度确认任务树、任务详情和运行配置无页面级横向溢出，控制台无项目错误。

## 证据

- 设计：[任务树、运行归属与试采转正式设计](../92-任务树与运行模式边界设计.md)。
- 决策：[ADR 0043](../adr/0043-任务树与试采转正式边界.md)。
- 后端：`api` 分组 221 项通过；`ruff check app` 通过。新增跨模式续采用例覆盖运行配置、`/api/tasks/{id}`、最近运行和任务树读模型，并验证 `PATCH .../config` 返回 409 且账本状态、限额和输入不变。
- 前端：72 个测试文件、445 项通过；`lint`、`typecheck`、`format:check`、`build` 通过。任务树测试覆盖“无运行子行、显示模式和运行数”，模式切换测试覆盖单任务编辑和批量转正式的活跃试采提示。
- 8765 走查（2026-12-03，重启后加载新后端与 `dist`）：任务树只显示任务行，任务行可见“正式”和“运行 2”，无运行展开按钮；任务详情概览仍显示当前运行和历史运行。跨模式运行 `web-c83f049aa822`（试采快照挂在正式任务下）的运行配置显示“任务已切换为正式采集；当前运行仍是试采，不能跨模式续采；请新建正式运行。”，且不显示“保存并继续采集”；运行详情显示“采集模式已切换，旧运行不能续采”和新建正式运行原因，无“续采此运行”链接。1280 与 390 宽度下 `scrollWidth` 均等于视口宽度，清理对话框和编辑任务对话框无横向溢出；重载后控制台捕获为空。
- 用户验收：2026-12-03 通过；验收范围为任务树、跨模式运行配置与运行详情、模式切换提示、1280／390 布局和控制台。真实账本未创建运行。
- 未覆盖：真实跨模式运行的站点访问和真实正式采集不在本切片内；只验证信息架构、服务端门禁和账本状态不变。8765 走查未执行保存、删除或新建运行。

## 风险与回滚

- 去掉任务树运行子行后，用户可能不熟悉从任务详情找运行；用任务行运行数、任务详情入口和右侧最近运行弥补，并在任务树测试中覆盖。
- 跨模式续采禁用依赖服务端读模型和写接口同时更新；只改前端会被 API 客户端绕过，只改后端会留下误导入口；两侧都要有测试。
- 模式切换提示若在批量动作中只显示 Toast，容易被忽略；需要在执行前可见，并明确“当前运行不变”。
- 同模式预算续采不能误伤；测试必须覆盖 `collection_mode` 相同、仅限额变化的续采。
- 回滚：恢复任务树运行子行、移除服务端跨模式门禁和提示；不涉及数据库迁移，已有运行和产物不受影响。
