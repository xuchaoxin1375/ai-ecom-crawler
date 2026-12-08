---
title: 构建 Agent 集中控制
spec_id: SPEC-126
document_type: spec
status: implemented
owner: OpenCode
design: ../126-构建Agent集中控制设计.md
visual_review:
updated: 2026-12-08
---

# SPEC-126：构建 Agent 集中控制

> **状态（2026-12-08，已实现待验收）**：`/builds` 已补行内暂停／继续／取消、当前页勾选批量控制和页眉独立构建状态胶囊；后端新增 `POST /api/builds/bulk/control`。与并行 [SPEC-125](SPEC-125.md) 共用同一条选择列和批量条：125 负责删除，本 spec 负责暂停／继续／取消，活动行仍可勾选。设计见 [126](../126-构建Agent集中控制设计.md)。

## 用户结果

后台同时跑着多个构建时，操作者可以在 `/builds` 列表直接暂停、继续或取消单个构建，也可以勾选当前页多条后一次批量处理，逐项看到成功、跳过和失败原因。页眉在有活动或排队构建时出现独立“构建”胶囊，一键进入活动构建筛选；空闲时不占位。

## 非目标

- 不新增统一运行中心，不合并采集运行与构建活动流。
- 不新增构建状态、数据库字段或迁移，不改单槽位队列和取消结清语义。
- 不做跨页全选全部匹配、定时批量、按站点或规则分组批量。
- 不实现强制中止在途或立即回收浏览器。
- 不控制 worker 进程、服务启停，不改构建详情页布局、审批和验证证据。
- 不做构建记录删除；删除由 [SPEC-125](SPEC-125.md) 负责。

## AC

| 编号 | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | `/builds` 行操作列显示当前可用主控制：`QUEUED`／`CREATED` 取消、`RUNNING` 暂停、`PAUSED` 继续；`PAUSING`／`CANCELLING`／`VALIDATING`／终态不显示控制按钮 |
| AC-01B | MUST | 构建详情页在有活跃会话（`RUNNING`／`PAUSING`／`PAUSED`）时提供“停止本轮”，二次确认后调用 `stop`；`CANCELLED`／`FINISHED`／`VALIDATING` 不提供 |
| AC-02 | MUST | 行内暂停或继续成功只更新该行状态字段并保留当前筛选与滚动位置；失败就地提示，不刷新整页 |
| AC-03 | MUST | 行内取消与批量取消都二次确认；确认后只处理可执行项，取消排队直接退出队列 |
| AC-04 | MUST | `/builds` 复用共享选择列和 `BulkActionBar`，批量条提供暂停／继续／停止本轮／取消，按钮按可执行项数量启用并显示数量；不可执行项计入跳过并保留选择 |
| AC-05 | MUST | 批量结果汇总成功／跳过／失败，最多列 3 条失败原因；成功行立即更新状态，失败和跳过项保留选择；部分失败不阻断其他项 |
| AC-06 | MUST | `POST /api/builds/bulk/control` 接受 `action` 与 1–100 个 `build_ids`（去重），逐项返回 `ok`／`code`／`state`；未知构建 `NOT_FOUND`、非法状态 `INVALID_STATE`、执行异常 `ERROR`；空列表由请求模型拒绝返回 422；构建不可用 409 `BUILD_UNAVAILABLE` |
| AC-07 | MUST | 批量控制串行执行，取消后由现有 `_drain_queue()` 补位；终态取消视为跳过，不重复写 trace；单条 `pause`／`resume`／`stop`／`cancel` 行为符合停止语义 |
| AC-07B | MUST | `stop` 写 `FINISHED`／`outcome=interrupted`／`error_class=user_stop`，保留 `session_id` 与工作区，`POST /continue` 能用同一 `build_id` 续跑；`QUEUED`、`VALIDATING` 与终态拒绝；记录终态后 `_finalize()` 不再跑主机验证或安装规则 |
| AC-08 | MUST | 页眉在有活动或排队构建时显示独立“构建”胶囊，文案与链接为 `/builds?state=active` 或 `?state=QUEUED`；空闲时完全隐藏；按 [122](../122-页眉状态按空间收纳设计.md) 的 Priority+ 收纳，收进“更多”菜单后链接目标一致 |
| AC-09 | MUST | 只读实例隐藏选择列与主控制，页眉状态仍可查看；构建服务未配置或禁用时不渲染控制入口 |
| AC-10 | MUST | 后端 `build` 分组、`ruff` 与 OpenAPI 快照通过；前端 `lint`／`typecheck`／`design:check`／`test`／`format:check`／`build` 通过 |
| AC-11 | MUST | 账本行存在但没有活跃会话时，`pause`／`resume` 返回 404 `NOT_FOUND`（消息含 `unknown build session`），不返回 500；`GET` 仍可读账本状态 |

## 接口与行为

### `POST /api/builds/bulk/control`

请求：

```json
{"action": "cancel", "build_ids": ["build-a", "build-b"]}
```

响应：

```json
{
  "action": "cancel",
  "succeeded": 1,
  "skipped": 1,
  "failed": 0,
  "items": [
    {"build_id": "build-a", "ok": true, "state": "CANCELLED", "outcome": "cancelled"},
    {"build_id": "build-b", "ok": false, "code": "INVALID_STATE", "state": "VALIDATING", "message": "cannot cancel build in state VALIDATING"}
  ]
}
```

- `action` 仅 `pause`／`resume`／`stop`／`cancel`；`build_ids` 去重后 1–100 个。
- 可执行状态：`pause` 仅 `RUNNING`；`resume` 仅 `PAUSING`／`PAUSED`；`stop` 为 `RUNNING`／`PAUSING`／`PAUSED`；`cancel` 为 `QUEUED`／`CREATED`／`RUNNING`／`PAUSING`／`PAUSED`。
- 逐项串行调用 `BuildManager` 现有单条方法，HTTP 整体返回 200，单项失败不阻断后续项。

### 停止语义

本 spec 提供三档停止：`pause`（工具边界暂停，可原地继续）、`stop`（打断当前回合、保留会话，可用同一 `build_id` 继续）、`cancel`（删除会话，不可继续）。前两档保留会话，取消才删除。

- 单条：`POST /api/builds/{build_id}/stop`，只受理 `RUNNING`／`PAUSING`／`PAUSED`，写 `FINISHED`／`outcome=interrupted`／`error_class=user_stop`。
- 批量：`action=stop`，效果同单条。
- 停止后 `POST /api/builds/{build_id}/continue` 沿用原会话继续，不创建新 build。
- `_finalize()` 对已终态记录直接返回，停止或取消后不会再跑主机验证或安装候选规则。
- 详见 [126 的停止语义](../126-构建Agent集中控制设计.md#停止语义暂停停止本轮与取消)。

### `POST /api/builds/{build_id}/stop`

```json
{"accepted": true, "build": {"build_id": "build-a", "state": "FINISHED", "outcome": "interrupted", "error_class": "user_stop"}}
```

- 只受理 `RUNNING`／`PAUSING`／`PAUSED`；`QUEUED`、`VALIDATING`、终态返回 409 `BUILD_CONFLICT`。
- 不删除会话；失败与成功隔着 `detach` 失败只记 warning。

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 后端批量控制 | OpenCode | `app/src/ecom_crawler/web/app.py` 的构建请求模型与路由、`app/src/ecom_crawler/builds.py` 的 `BuildManager.stop` 与 `_finalize` 终态守卫、`app/schemas/openapi.json`、`app/tests/test_builds.py` | 构建状态机、单条接口语义、账本结构、采集执行器、取消语义 | 设计确认 | AC-06、AC-07、AC-07B、AC-10、AC-11 | `python app/tests/run.py build`、`ruff check app`、OpenAPI 快照 | `test_stop_*`、`test_bulk_stop_*`、`test_control_without_a_live_session_*` 通过 | IMPLEMENTED |
| T-02 列表行内控制与批量条 | OpenCode | `app/frontend/src/features/builds/BuildsPage.tsx`、`app/frontend/src/lib/api.ts`、`app/frontend/src/features/builds/BuildsPage.test.tsx` | 构建详情、任务、运行和规则页面行为；删除弹窗（SPEC-125） | T-01 的接口契约 | AC-01～AC-05、AC-09、AC-10 | 前端 `lint`／`typecheck`／`design:check`／`test`／`format:check`／`build` | 全量 110 文件 711 项、verify 通过 | IMPLEMENTED |
| T-03 页眉构建状态 | OpenCode | `app/frontend/src/app/HeaderStatus.tsx`、`AppShell.tsx`、`headerOverflow.ts`、对应测试 | 页眉品牌区、命令入口、服务状态、其他胶囊语义 | 无 | AC-08、AC-10 | 前端 `test`／`format:check`／`build`；8765 走查 | 页眉测试 20 项、临时 8899 与 8765 走查 | IMPLEMENTED |
| T-03B 详情与批量“停止本轮” | OpenCode | `app/frontend/src/features/builds/BuildDetailPage.tsx`、`BuildsPage.tsx`、`app/frontend/src/lib/api.ts` 及测试 | 构建详情其他视图、删除弹窗（SPEC-125）、任务与运行页 | T-01 的 `stop` 契约 | AC-01B、AC-04、AC-10 | 前端 `test`／`typecheck`／`lint`／`build` | `BuildsPage.test.tsx` 停止本轮用例、构建相关 82 项通过 | IMPLEMENTED |
| T-04 文档与索引 | OpenCode | 本 spec、`docs/126`、`docs/122` 构建胶囊段 | `docs/15`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md` 由协调者更新 | T-01～T-03 | 链接与导出校验 | `check_docs_links.py --require-tracked`、导出复核 | 269 文件 2848 条链接、导出 280 文件复核通过 | IMPLEMENTED |

## 验证记录

实际执行（2026-12-08）：

- 后端：`build` 分组通过；新增 `test_bulk_control_cancels_running_and_queued_builds`、`test_bulk_pause_skips_queued_and_reports_unknown_builds`、`test_bulk_pause_and_resume_round_trip`、`test_bulk_stop_marks_only_live_builds_interrupted`、`test_stop_interrupts_turn_and_keeps_session_for_continue`、`test_stop_rejects_terminal_and_queued_builds`、`test_control_without_a_live_session_reports_not_found`；其中停止用例覆盖去重、终态跳过、`QUEUED` 拒绝、会话保留与同一 `build_id` 继续；`ruff check app` 通过。
- 前端：`npm run verify` 全量通过（110 文件 711 项），构建相关 9 文件 82 项含新增“停止本轮”批量用例；`format:check`、`build` 通过，`BuildsPage` chunk 24.22 kB／8.68 kB gzip，主包 456.87 kB 无 500 kB 警告。
- 临时 8899 账本：合成 `RUNNING`／`QUEUED`／`PAUSED` 三条记录，页眉显示“构建 活动 2 · 排队 1”，行内控制与批量条按预期出现，批量取消确认后提示“成功 2 个”、计数同步归零；无会话记录点继续由 500 变为 404。备份账本副本，未改动真实账本，实例已停止。
- 文档：`check_docs_links.py --require-tracked` 269 文件 2848 条链接通过；导出 280 文件与导出复核通过。

## 未覆盖与已知边界

- 未在 8765 真实账本上点击批量暂停／取消；行内控制与批量条由组件测试和临时账本用例覆盖。
- 未验证真实运行中的构建被并发取消、补位构建在列表中的刷新时序。
- 未重测 Firefox／WebKit、读屏和真实触屏。
- 页眉胶囊的宽度扫描沿用现有 `headerOverflow` 用例，未在 320–1600 全宽度重新截图。

## 停止条件

- 需要新增构建状态、改取消结清语义或强制中止在途：停下，另立切片。
- 需要把本切片扩展成统一运行中心或合并活动流：停下，先确认信息架构。
- 需要跨页全选全部匹配或定时批量：停下，另立切片。
- 与 SPEC-125 的选择列或批量条语义冲突：停下报告，不覆盖并行实现。
