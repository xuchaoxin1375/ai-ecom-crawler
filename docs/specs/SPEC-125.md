---
title: 构建记录列表与批量删除
spec_id: SPEC-125
document_type: spec
status: implemented
owner: OpenCode
design: ../125-构建记录列表与批量删除设计.md
visual_review: 2026-12-08 1280/390/320
updated: 2026-12-08
---

# SPEC-125：构建记录列表与批量删除

> **状态（2026-12-08）**：项目方确认保留 `/builds` 现有标准／紧凑列表，复用并行「构建 Agent 集中控制」切片已交付的勾选、全选和底部批量条，补入批量删除；删除为永久删除，同时清理构建记录、续话记录和 `out/builds/<build_id>` 工作区，不进入回收站。活动构建、被规则版本或反馈引用的构建阻断。设计见 [125](../125-构建记录列表与批量删除设计.md)。

## 用户结果

操作者可以在 `/builds` 列表里勾选多条构建记录，看到已选数量和工作区占用，点击「删除所选…」后一次预检、一次确认并完成永久删除。单行也可以通过更多菜单删除。活动构建和仍被规则版本或验收反馈引用的构建会显示具体阻断原因，不会被误删。删除成功后列表刷新并提示释放空间；失败保留弹窗和选择，便于重试。

## 非目标

- 不新增构建记录的卡片／列表切换，不重排现有标准／紧凑表格。
- 不重做选择列和批量暂停／继续／取消；这些复用并行「构建 Agent 集中控制」切片的已交付实现。
- 不实现回收站、还原、软删除或跨页全选全部匹配。
- 不新增批量重构建或重跑；批量暂停／继续／取消沿用现有实现。
- 不删除规则版本、规则文件、任务、运行、反馈或 OpenCode 外部会话。
- 不改变现有「清理构建工作区」只释放文件、保留记录的语义。

## 前置与现状

- `/builds` 已使用 `DataTable` 和 `useTablePreferences`，支持标准／紧凑密度、列宽、列显隐、排序和卡片模式。
- `DataTable` 已支持 `selection`；`useRowSelection`、`BulkActionBar` 和 `RowActionsMenu` 可复用。
- `builds`、`build_continuations` 表以 `build_id` 关联；`rule_versions.source_build_id` 和 `quality_feedback.repair_build_id` 可能引用构建。
- 构建工作区固定为 `<out>/builds/<build_id>`；已有清理接口只删除目录。
- `data_cleanups` 可用于审计；现有写请求守卫会拒绝只读服务的写操作。
- 前端契约要求复用 `DataTable`／`ListTable`、`Button`、`Checkbox`、`BulkActionBar`、`RowActionsMenu`、`Toast` 等共享组件（[120](../120-前端开发契约.md)）。

## AC

| 编号 | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | `/builds` 标准与紧凑视图复用现有 44px 粘性选择列和批量条；表头全选只作用于当前可见行；排序和密度切换保留选择，搜索、状态和模式变化清空选择；活动构建仍可勾选用于暂停或取消 |
| AC-02 | MUST | 选择后底部 `BulkActionBar` 显示已选 N 条构建、现有暂停／继续／取消和新增「删除所选…」、清除选择；页面底部预留空间；只读服务由服务端拒绝删除 |
| AC-03 | MUST | 行操作菜单提供「删除构建…」，活动构建禁用并说明原因；单行和批量删除打开同一弹窗，弹窗打开时冻结构建编号 |
| AC-04 | MUST | 删除弹窗显示预检中的已选／可删除数量、工作区总大小和文件数、缺失编号、逐项阻断原因；被规则版本引用时显示 `rule_id@version`，被反馈引用时显示反馈编号和任务编号；预检失败可重试 |
| AC-05 | MUST | 有阻断时确认禁用，并提供「只删除可删除的 N 条」按预检结果缩小范围；全部可删除时仍需勾选「我已了解构建记录、工作区文件和证据不可恢复」才能确认 |
| AC-06 | MUST | 确认后调用一次批量删除；成功关闭弹窗、移除记录、清空选择、刷新列表并提示删除数量和释放空间；失败保留弹窗、错误和选择，不把失败写成成功 |
| AC-07 | MUST | 后端 `delete-preview` 返回 `items`、`missing`、`deletable_build_ids`、`blocked_build_ids`、`blockers`、`can_delete`、`total_bytes` 和 `total_files`；`build_ids` 去重后 1–100 个，空列表返回 400 `INVALID_BUILD_IDS` |
| AC-08 | MUST | 后端批量删除缺少 `accept_delete=true` 返回 409 `BUILD_DELETE_CONFIRMATION_REQUIRED`；不存在返回 404 `BUILD_NOT_FOUND` 并带 `missing`；活动构建、规则版本引用或反馈引用返回 409 `BUILD_DELETE_BLOCKED` 并带完整预检，不删除任何记录 |
| AC-09 | MUST | 删除顺序为先清理 `<out>/builds/<build_id>` 工作区，再在一个事务中删除 `build_continuations` 和 `builds`；文件残留返回 409 `BUILD_DELETE_FILES` 和残留路径，账本记录保留；成功删除不级联删除规则版本、规则文件、任务、运行或反馈 |
| AC-10 | MUST | 每次批量删除写一条 `data_cleanups`，`target_type=build`、`level=build_record`、`components=["build_record","build_workspace"]`、`disposition=purge`，记录构建编号、字节和文件数；文件残留时状态为 `PARTIAL`，成功为 `DONE` |
| AC-11 | MUST | 同一 `request_id` 成功后重放返回原清理结果并标记 `duplicate=true`；同一编号用于不同构建集合返回 409 `BUILD_DELETE_CONFLICT`；执行中重放返回 409 `BUILD_DELETE_IN_PROGRESS` |
| AC-12 | MUST | 删除只接受 `<out>/builds/<build_id>` 推导路径，不读取数据库中的任意 `workspace` 路径做递归删除；`build_id` 不接受路径分隔符和 `..` |
| AC-13 | MUST | 只读服务拒绝预检以外的写请求；后端 `api`／`ruff`／OpenAPI 快照、前端 `lint`／`typecheck`／`test`／`format:check`／`design:check`／`build` 通过 |
| AC-14 | MUST | 1280／390／320 无页面级横向溢出；弹窗打开时焦点进入取消按钮，关闭后回到触发点；标准与紧凑视图的复选框、批量条和弹窗可用键盘操作 |
| AC-15 | SHOULD | 删除成功后保留当前筛选、排序和密度；被删除记录从当前列表消失，计数随刷新更新 |

## 接口与行为

### `POST /api/builds/delete-preview`

请求：

```json
{"build_ids": ["build-a", "build-b"]}
```

响应：

```json
{
  "requested": 2,
  "items": [
    {
      "build_id": "build-a",
      "site_key": "example.fr",
      "state": "FINISHED",
      "outcome": "succeeded",
      "workspace_exists": true,
      "bytes": 1048576,
      "files": 12,
      "continuations": 1,
      "rule_references": [],
      "feedback_references": [],
      "blockers": [],
      "can_delete": true
    }
  ],
  "missing": [],
  "deletable_build_ids": ["build-a"],
  "blocked_build_ids": ["build-b"],
  "blockers": [
    {
      "build_id": "build-b",
      "code": "BUILD_REFERENCED_BY_RULE",
      "message": "被规则版本 task-n-example@2026.12.05-5 引用"
    }
  ],
  "can_delete": false,
  "total_bytes": 1048576,
  "total_files": 12
}
```

- `build_ids` 去重后 1–100 个；空列表或全空白返回 400 `INVALID_BUILD_IDS`。
- 活动构建阻断码 `BUILD_ACTIVE`；规则版本引用 `BUILD_REFERENCED_BY_RULE`；反馈引用 `BUILD_REFERENCED_BY_FEEDBACK`。
- 预检只读，不写审计、不移动文件。

### `POST /api/builds/batch-delete`

请求：

```json
{
  "build_ids": ["build-a"],
  "request_id": "build-delete-<uuid>",
  "accept_delete": true
}
```

响应：

```json
{
  "deleted": 1,
  "build_ids": ["build-a"],
  "bytes": 1048576,
  "files": 12,
  "cleanup": {"request_id": "build-delete-...", "status": "DONE"}
}
```

错误：

- 400 `INVALID_BUILD_IDS`
- 404 `BUILD_NOT_FOUND`，details 含 `missing`
- 409 `BUILD_DELETE_CONFIRMATION_REQUIRED`
- 409 `BUILD_DELETE_BLOCKED`，details 含完整预检
- 409 `BUILD_DELETE_FILES`，details 含 `residual_paths`
- 409 `BUILD_DELETE_CONFLICT` / `BUILD_DELETE_IN_PROGRESS`
- 409 `BUILD_DELETE_REQUEST_REUSED`（同一编号失败或部分完成后重试）

### 数据与文件

- 删除记录前复查活动状态、规则版本引用和反馈引用；竞态阻断时不删除账本行。
- 工作区只按 `<out>/builds/<build_id>` 推导；路径不存在按 0 字节处理。
- 工作区删除失败时保留账本记录；成功删除文件后账本事务失败时记录仍在，重试可继续。
- 删除不进入回收站；规则版本、任务、运行、反馈和 OpenCode 会话保留。

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 后端预检、批量删除与审计 | OpenCode | `app/src/ecom_crawler/runtime/store.py`、`app/src/ecom_crawler/web/app.py` 的构建路由与请求模型、`app/tests/test_build_delete.py`、`app/tests/run.py`、`app/schemas/openapi.json` | 构建状态机、规则版本状态机、采集执行器、回收站语义 | 设计确认 | AC-07～AC-13 的后端部分 | `python -m uv run --project app --extra dev --frozen python app/tests/run.py api`、`ruff check app`、OpenAPI 快照 | `api` 442 项、删除专项 11 项、ruff、OpenAPI 快照 | IMPLEMENTED |
| T-02 列表选择、批量条与删除弹窗 | OpenCode | `app/frontend/src/features/builds/BuildsPage.tsx`、新增 `BuildDeleteDialog.tsx` 及测试、`app/frontend/src/lib/api.ts` | 构建详情、任务、运行和规则页面行为 | T-01 的接口契约 | AC-01～AC-06、AC-14、AC-15 | 前端 `lint`／`typecheck`／`test`／`format:check`／`design:check`／`build` | 删除相关 3 个文件 8 项、lint／typecheck／design:check／build、390／320 截图 | IMPLEMENTED |
| T-03 文档、8765 走查与证据 | OpenCode | 本 spec、`docs/125`、`docs/30`（如确需）；共享文件由协调者更新 | `docs/15`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md` | T-01、T-02 | AC-14 和真实入口走查 | 全部校验命令、8765 走查、证据落盘 | 8765 真实预检与临时 8898 成功删除、测试计数、截图 | IMPLEMENTED |

## 共享文件

`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；完成后回报测试计数、8765 入口和证据路径。

## 停止条件

- 需要回收站还原、软删除或跨页全选全部匹配：停下，另立切片。
- 需要删除规则版本、规则文件、任务、运行或反馈：停下，先确认级联语义。
- 需要删除 OpenCode 外部会话或共享会话：停下，先确认会话归属。
- 需要绕过引用阻断或活动状态阻断：停下，不用界面或接口绕过。
- 需要读取数据库任意 `workspace` 路径做递归删除：停下，改回工作区根目录推导。
- 同一失败重复两次、并行改动冲突或范围扩大：停下报告，不覆盖。

## 验证记录

实际执行（2026-12-08）：

- 后端：`api` 442 项通过；删除专项 `test_build_delete` 11 项通过，覆盖预检阻断（活动、规则版本、反馈）、缺失与空编号、空请求编号、确认位、成功删除记录／续话／工作区、审计 `DONE`、请求编号重放与冲突、工作区删除失败 `PARTIAL`、不跟随记录中的外部工作区路径；`ruff check app` 通过；OpenAPI 快照已重生成。
- 前端：删除相关 3 个测试文件 8 项通过（`BuildDeleteDialog` 3 项、`BuildsPage.delete` 1 项、并行 `BuildsPage` 4 项）；`npm run lint`、`npm run typecheck`、`npm run design:check`、`npm run build` 通过，`BuildsPage` chunk 24.22 kB／8.69 kB gzip，主包 456.87 kB 无 500 kB 警告。全量 `npm test` 709 项通过、2 项失败，失败集中在并行页眉改动 `headerOverflow.test.ts` 的预期项（新增 `build` 未进测试），与本切片无关；全量 `format:check` 被并行未格式化的 `HeaderStatus.tsx`／`HeaderAgentStatus.test.tsx` 阻断，本切片文件单独通过。
- 8765 实际入口：选择两条构建打开删除预检，显示“已选 2 条，可删除 1 条”、工作区 7.3 MB／145 个文件、规则版本 `task-n-ff444e03c9a6@2026.12.05-5` 阻断；“只删除可删除的 1 条”后确认框启用；行菜单「删除构建…」打开同一弹窗；紧凑视图、390×844 和 320×720 卡片均可用，页面横向溢出 0，控制台 0 错误。未在真实账本执行删除。1280／390／320 弹窗截图在仓库外 `workbench/build-delete-20261208/`。
- 临时 8898 实例：用单条 `build-e2e-delete` 合成构建走完整删除，列表从 1 条变为 0 条并提示“已删除 1 条构建记录，释放 10 B”；账本 `builds`／`build_continuations` 均为 0，工作区目录不存在，`data_cleanups` 为 `DONE`、10 字节、2 文件、summary 含构建编号。临时实例和目录已停止并清理。
- 文档：`check_docs_links.py` 268 文件／2834 条链接通过；`check_examples.py`、导出 279 文件和导出复核通过。
