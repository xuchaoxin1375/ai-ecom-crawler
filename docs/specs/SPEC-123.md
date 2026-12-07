---
title: 规则版本删除与批量删除
spec_id: SPEC-123
document_type: spec
status: implemented
owner: OpenCode
design: ../123-规则版本删除与批量管理设计.md
updated: 2026-12-07
---

# SPEC-123：规则版本删除与批量删除

> **状态（2026-12-07）**：T-01～T-03 已实现并自验，待项目方在 8765 验收。范围包含规则版本单版本删除、批量删除，以及可选的关联运行彻底删除；不包含版本退役、候选拒绝、批量设为当前、批量运行或批量导出。

## 用户结果

操作者在任务详情「规则」页签能看到并清理未引用的旧规则版本：单版本可以移入回收站或彻底删除；也可以多选版本，一次查看聚合预检、排除被引用项并完成批量清理。若旧规则不再保留数据，可以显式勾选“同时彻底删除关联运行”，在一次确认里删除使用该版本的运行记录、结果、过程数据和关联反馈，再删除版本。当前版本不能被删除；未结束运行、活跃构建、任务定义、反馈或站点指针引用继续阻断，已结束构建、激活审计和子版本血缘只警告。

## 非目标

- 不实现规则版本退役、候选拒绝、批量设为当前、批量运行或批量导出。
- 不提供跨任务或跨站点的规则版本维护列表。
- 不改变默认规则版本删除政策、回收站语义、任务当前规则指针、运行状态机、采集执行器和构建验证；关联运行清理是显式可选项，默认关闭。
- 不改变现有单版本清理接口在 `purge_associated_runs=false` 时的调用方行为；批量新增接口和 UI。
- 不做异步清除队列、tombstone 或规则文件自动回收；关联运行清理同步执行。

## 前置与现状

- 规则页签来自 [SPEC-119](SPEC-119.md)，版本列表使用 `DataTable` 和卡片视图，共享排序与视图偏好。
- 删除政策来自 [68](../68-批量清理与回收站设计.md)；单版本接口已经存在，但任务规则版本没有入口。
- 前端已有 `useRowSelection`、`Checkbox`、`BulkActionBar` 和 `ConfirmActionDialog` 模式；表格选择列参考 `TasksPage`，批量条参考 `TrashPage`。
- 批量规则版本删除在 68 中后置；本 spec 只补这个缺口，不重开 68 的其他后置项。

## 已确认

- 项目方在 2026-12-07 确认：补删除旧版本，批量操作只做批量删除。
- 项目方在 2026-12-07 确认：删除版本时可选、默认关闭地彻底删除关联运行；运行记录、结果、过程数据和关联反馈一起永久删除。
- 项目方在 2026-12-07 确认：子版本血缘从硬阻断降为警告，避免线性派生链上的旧版本全部不可删。
- 当前版本不可删除；其他版本按引用政策在预检中阻断或放行。
- 批量删除默认移入回收站，彻底删除保留现有不可恢复确认。
- 批量删除采用聚合预检和一次请求；任一版本阻断时整批不执行。

## 约束与 Oracle

- 批量请求的版本必须属于同一个 `rule_id`，去重后 1～200 个。
- 预检必须显示每个版本的状态、文件大小、阻断项、警告和可清理版本。
- 执行前再次复查状态、哈希和引用；任一版本阻断返回 409，不删除任何版本。
- 关联运行按 `plan_id`／`plan_version`／`rule_sha256` 匹配，去重后处理；只有全部运行已结束且没有活跃构建引用时才允许勾选。
- 关联运行清理默认关闭；执行时必须带 `accept_run_purge`，并使用 `purge_feedback=True` 删除关联反馈。
- 先清理关联运行，再删除版本；运行清理失败不删除版本；版本删除失败时已删除运行不回滚，但必须报告。
- 回收站文件移动失败、账本事务失败必须有回滚；`purge` 文件残留必须返回 `PARTIAL` 和残留路径。
- 批量使用一条 `data_cleanups` 汇总审计；每个版本保留一条 `rule_cleanups`，关联运行清理另写一条运行审计；派生请求编号不得与唯一约束冲突。
- 同一 `request_id` 重放返回同一批结果；执行中的请求返回 409。
- 只读服务不显示选择、全选、批量条和删除动作；写接口继续拒绝。
- Oracle 是后端账本、文件系统、API 契约、前端组件测试、8765 走查和截图，不是实现者自述。

## 接口与行为

### 批量预检

`POST /api/rules/{rule_id}/versions/batch-cleanup-preview`

请求：

```json
{
  "versions": ["2026.12.04-1", "2026.12.05-2"]
}
```

响应：

```json
{
  "rule_id": "task-n-ff444e03c9a6",
  "versions": ["2026.12.04-1", "2026.12.05-2"],
  "items": [],
  "blockers": {},
  "warnings": {},
  "deletable_versions": ["2026.12.04-1"],
  "can_proceed": false,
  "total_bytes": 0
}
```

- 版本不存在返回 404 `RULE_NOT_FOUND`，响应细节带版本号。
- 版本不属于该 `rule_id` 时同样返回 404。
- `items` 复用 `RuleVersionCleanupPreview` 结构。

### 关联运行预检

`POST /api/rules/{rule_id}/versions/runs-preview`

请求：

```json
{
  "versions": ["2026.12.05-2"]
}
```

响应：

```json
{
  "rule_id": "task-n-ff444e03c9a6",
  "versions": ["2026.12.05-2"],
  "run_ids": ["web-78d8e8aa7d71"],
  "run_count": 1,
  "total_bytes": 12582912,
  "can_proceed": true,
  "items": [
    {
      "task_id": "web-78d8e8aa7d71",
      "state": "PAUSED",
      "outcome": null,
      "bytes": 12582912,
      "feedback_count": 0,
      "can_purge": false,
      "blockers": ["运行状态为 PAUSED，只有已结束的运行可以清理或删除"]
    }
  ]
}
```

- `items` 按运行编号去重；同一运行被多个版本引用时只出现一次。
- `can_proceed` 只有在全部运行 `can_purge` 时为 true。
- 运行状态、活跃构建和反馈计数用于前端确认，不改变运行清理的既有阻断。

### 批量清理

`POST /api/rules/{rule_id}/versions/batch-cleanup`

请求：

```json
{
  "versions": ["2026.12.04-1"],
  "disposition": "trash",
  "request_id": "rule-batch-cleanup-...",
  "accept_trash": true,
  "purge_associated_runs": true,
  "accept_run_purge": true,
  "reason": "从任务详情批量清理未引用的规则版本和弃用运行",
  "actor": "local-user"
}
```

响应：

```json
{
  "cleanup_id": "cln-...",
  "rule_id": "task-n-ff444e03c9a6",
  "versions": ["2026.12.04-1"],
  "disposition": "trash",
  "status": "DONE",
  "total_bytes": 12345,
  "moved_to_trash": true,
  "trash_ids": ["tr-..."],
  "run_cleanup": {
    "cleanup_id": "cln-...",
    "run_ids": ["web-78d8e8aa7d71"],
    "status": "DONE",
    "bytes": 12582912,
    "results": []
  },
  "residual_paths": [],
  "results": []
}
```

- `disposition=trash` 且缺少 `accept_trash` 返回 409 `RULE_CLEANUP_CONFIRMATION_REQUIRED`。
- 任一版本阻断返回 409 `RULE_CLEANUP_BLOCKED`，`details.items` 给出逐版本阻断。
- `purge_associated_runs=true` 且缺少 `accept_run_purge` 返回 409 `RULE_RUN_CLEANUP_CONFIRMATION_REQUIRED`；任一运行不可彻底删除时返回 409 `RULE_RUN_CLEANUP_BLOCKED`，`details.items` 给出运行阻断；此时版本不删除。
- 同一请求编号用于其他规则或版本集合返回 409 `RULE_CLEANUP_CONFLICT`。
- 请求执行中重放返回 409 `RULE_CLEANUP_IN_PROGRESS`。
- `results` 复用单版本清理结果结构，按请求版本顺序返回。
- `run_cleanup` 在未勾选关联运行清理时为 null；勾选时包含运行审计、逐运行结果、字节和残留。

### 规则页签

- 表格左侧增加 44px 粘性复选框列；表头全选只对当前可见且非当前的版本生效。
- 当前版本复选框禁用并给原因；只读服务不显示复选框列。
- 卡片视图在标题前提供复选框，排序工具条提供全选。
- 选择按版本号保存，表格和卡片共享；排序和视图切换保留，任务或规则身份变化清空。
- 版本行增加「删除版本…」；当前版本不显示。表格使用紧凑危险图标按钮并带可访问名称，卡片使用带文字的危险按钮。
- 底部使用共享 `BulkActionBar`，动作为「删除所选…」和清除选择；选择时页面底部预留空间。
- 批量弹窗显示冻结的版本列表、总大小、阻断、警告、可清理数量、处理方式和确认；支持「只保留可清理的 N 个」。
- 如果选中版本包含当前待确认更新，弹窗提示删除后更新提示消失。
- 关联运行选项默认不勾选；勾选后读取运行预检，显示运行数、状态、占用、关联反馈和阻断；只有全部可删时允许确认。
- 勾选说明必须写明运行记录、结果、过程数据和关联反馈永久删除、不可恢复；未结束运行或活跃构建阻断。
- 成功后刷新规则读模型和任务树，显示逐项结果；失败保留弹窗和错误。

## AC

| 编号 | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 非当前版本显示「删除版本…」，当前版本和只读服务不显示；点击打开现有单版本清理弹窗 |
| AC-02 | MUST | 单版本可移入回收站或彻底删除；成功后列表、任务树和提示更新；阻断、哈希不一致和文件缺失有可读原因 |
| AC-03 | MUST | 表格和卡片都可选择版本；全选排除当前版本；切换视图和排序不丢选择；切换任务清空选择 |
| AC-04 | MUST | 批量预检显示版本数、总大小、阻断和警告；可只保留可清理版本；没有可清理版本时确认禁用 |
| AC-05 | MUST | 批量执行一次请求、一次确认；全部可执行才删除；任一阻断不删除任何版本；结果逐项可读 |
| AC-06 | MUST | 批量移入回收站产生逐版本条目；汇总审计和逐版本清理记录可追溯；同一请求重放不重复写入 |
| AC-07 | MUST | 当前版本、被运行、任务定义、反馈或站点指针引用的版本阻断；已结束构建、激活审计和子版本血缘只警告 |
| AC-08 | MUST | 只读服务没有选择、全选、批量条和删除动作；写接口继续拒绝 |
| AC-09 | MUST | 1280、390、320 无页面级横向溢出；复选框、全选、批量条、弹窗和确认可用键盘完成；批量条不遮挡最后一行 |
| AC-10 | MUST | 查看源码、用此版本运行、设为当前、任务树、运行详情和构建候选清理不受影响；后端 `api`、`ruff`、OpenAPI 快照、前端 lint／typecheck／test／format／build／design:check 和 8765 走查通过 |
| AC-11 | MUST | 版本被运行时默认仍阻断；勾选“同时彻底删除关联运行”后显示运行数、状态、占用和阻断；全部可删时先永久删除运行及反馈，再删版本；未结束运行、活跃构建或其他阻断时不能确认；运行清理失败不删版本，结果逐项可读 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 批量预检、关联运行与清理 | OpenCode | `app/src/ecom_crawler/web/app.py` 的规则清理路由、模型和辅助函数；`app/src/ecom_crawler/runtime/store.py` 的规则清理事务和关联运行查询；`app/tests/test_workbench.py`；`app/schemas/openapi.json` | 规则状态机、采集执行器、构建验证、现有单版本接口默认语义 | 设计确认 | AC-04～AC-07、AC-11 的后端回归通过 | `python -m uv run --project app --extra dev --frozen python app/tests/run.py api`、`ruff check app`、OpenAPI 快照 | `api` 278 项通过 | IMPLEMENTED |
| T-02 规则页签单版本入口 | OpenCode | `app/frontend/src/features/workbench/WorkbenchTaskRulesTab.tsx`、`app/frontend/src/features/rules/RuleVersionCleanupDialog.tsx`、对应测试 | 规则页签其他视图、任务数据区、运行详情 | T-01 的接口可先按契约联调 | AC-01、AC-02 | 前端 `npm test`、`npm run lint`、`npm run typecheck` | 前端 93 文件 620 项 | IMPLEMENTED |
| T-03 批量选择、弹窗与关联运行 | OpenCode | `app/frontend/src/features/workbench/WorkbenchTaskRulesTab.tsx`、新增 `app/frontend/src/features/rules/RuleVersionBatchCleanupDialog.tsx`、`app/frontend/src/features/rules/RuleVersionCleanupDialog.tsx`、`app/frontend/src/lib/api.ts`、对应测试 | 共享 `DataTable`／`BulkActionBar` 的外观契约；任务树和运行详情 | T-02 | AC-03～AC-05、AC-08、AC-09、AC-11 | 前端 `npm test`、`npm run design:check`、`npm run format:check`、`npm run build` | 前端 93 文件 620 项、8765 走查 | IMPLEMENTED |
| T-04 验证与文档 | OpenCode | `docs/123`、本 spec、`docs/68`、`docs/119`、`docs/117`；共享文件由协调者更新 | 其他设计正文 | T-01～T-03 | AC-10 通过；8765 走查和证据落盘 | 全部校验命令、8765 走查 | 8765 `n-ff444e03c9a6` 1280／390 走查 | IMPLEMENTED |

## 共享文件

`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；完成实现后由负责人回报测试计数、8765 入口和证据路径。

## 停止条件

- 需要规则版本退役、候选拒绝、批量设为当前、批量运行或批量导出：停下，留给后续切片。
- 需要改变默认规则版本删除政策、回收站语义或任务当前规则指针：停下，更新设计并请用户确认。
- 批量执行无法保证全部可执行才删除，或需要改成允许部分成功：停下，先确认语义。
- 需要把关联运行清理改成默认行为、隐式级联或回收站可还原：停下，更新设计并请用户确认。
- 需要新增数据库表、改变 `rule_cleanups.request_id` 唯一约束或引入异步清除队列：停下，更新设计并请用户确认。
- 同一失败重复两次、并行改动冲突或范围扩大：停下报告，不覆盖。

## 验证记录

实际执行（2026-12-07）：

- 后端：`api` 278 项通过；`ruff check app` 通过；OpenAPI 快照已重生成。新增用例覆盖子版本血缘降为警告、批量预检阻断、批量全有或全无与重复请求、单版本关联运行清理、暂停运行阻断。
- 前端：93 个测试文件 620 项通过（`--maxWorkers=2`）；`lint`、`typecheck`、`design:check`、`format:check`、`build` 通过。新增用例覆盖单版本删除、批量选择与一次请求。
- 8765 用 `n-ff444e03c9a6` 走查：规则页签 6 条版本、当前版本复选框禁用、表格与卡片双视图、单版本弹窗显示子版本与已结束构建警告、`0` 个关联运行提示、批量选中 2 个版本后批量弹窗显示总量和可清理数量；1280／390／320 无页面级横向溢出。
- 未在真实账本执行删除或关联运行清理；破坏性路径由后端临时账本测试覆盖。删当前版本仍由状态门禁和服务端阻断。

## 变更记录

- 2026-12-07：项目方确认补规则版本删除和批量删除；创建设计 123 与本 spec。
- 2026-12-07：项目方确认可选的关联运行彻底删除，默认不勾选。
- 2026-12-07：项目方确认子版本血缘从硬阻断降为警告。
- 2026-12-07：T-01～T-04 实现并自验，状态改为 `implemented`，待项目方验收。
