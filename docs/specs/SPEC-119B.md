---
title: 按历史规则启动与任务详情数据维护
spec_id: SPEC-119B
document_type: spec
status: implemented
owner: OpenCode
design: ../119-规则版本选择与任务数据维护设计.md
updated: 2026-12-06
---

# SPEC-119B：按历史规则启动与任务详情数据维护（P1 + P2）

> **状态（2026-12-06）**：P1 和 P2 已实现，等待项目方验收。P1 让启动预览和启动接口接受可选 `rule_version`，历史规则必须显式确认，运行快照记录所选版本且不改任务当前规则；P2 在任务详情数据页签提供「数据维护」卡，复用清理对话框并隐藏删除任务。P0 见 [SPEC-119](SPEC-119.md)。

## 目标

- 用户能从规则版本行用任意 `active`／`superseded` 版本新建一次运行，用于对照旧规则或复现问题。
- 历史规则启动显式确认，预览同时显示本次运行规则和任务当前规则。
- 运行结果按现有规则标记 `STALE_RULE`，不替换任务当前数据，不改任务当前规则指针。
- 任务详情内直接进入两种数据清理：逻辑清空当前数据、清理磁盘文件。
- 清理对话框在任务详情中不出现“删除任务及全部数据”和“移出任务树”。

## 非目标

- 不改变运行状态机、采集执行器、规则 schema、构建验证算法和 worker 调度。
- 不在启动对话框提供“同时设为当前规则”；切换仍在版本行单独操作。
- 不新增运行级“规则类型”字段；用现有 `plan_version`、`rule_sha256` 与任务当前规则比较。
- 不改变工作台任务树、运行详情和构建详情的既有入口。
- 不迁移 `design-contract-baseline.json` 中 13 个存量原生控件。

## 已确认决策

| 决策 | 采用方案 | 不采用 |
| --- | --- | --- |
| 历史规则确认 | 独立 `acknowledge_historical` 与 409 `HISTORICAL_RULE_ACK_REQUIRED` | 复用 `acknowledge_stale` 或只在前端提示 |
| 预览字段 | 同时返回 `task_version`（本次运行）和 `current_version`（任务当前） | 只返回一个版本号让用户自己比对 |
| 运行快照 | `task.plan_version`／`rule_sha256` 记录所选版本，另写 `rule_version_override` 输入标记 | 新建运行规则类型字段或改写任务指针 |
| 数据清理入口 | 数据页签「数据维护」卡，两种语义并列 | 继续只放在运行详情 |
| 清理对话框约束 | `allowDeleteTask={false}` 隐藏删除任务和移出任务树，默认值 `true` 保留原入口 | 复制一份专用清理对话框 |

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 完成判据 |
| --- | --- | --- | --- | --- |
| T-01 启动接口支持版本 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_workbench.py`、`app/schemas/openapi.json` | 运行状态机、规则 schema、构建验证 | 预览与启动接受 `rule_version`；历史规则确认；快照记录所选版本；指纹与市场门禁沿用 |
| T-02 规则页签运行入口 | OpenCode | `app/frontend/src/features/workbench/WorkbenchTaskRulesTab.tsx`、`ruleVersions.ts`、`WorkbenchTaskDetailPage.tsx`、`WorkbenchStartDialogs.tsx`、`app/frontend/src/lib/api.ts`、对应测试 | 任务数据区、CSV 预览 | 版本行提供“用此版本运行”，当前版本不显示；启动对话框显示本次运行规则与任务当前规则 |
| T-03 数据维护卡 | OpenCode | `app/frontend/src/features/workbench/WorkbenchTaskDataTab.tsx`、`WorkbenchCleanupDialog.tsx`、对应测试 | 工作台任务树清理入口 | 数据页签两步进入两种清理；对话框隐藏删除任务和移出任务树 |
| T-04 验证与文档 | OpenCode | 本 spec、设计 119、`docs/15-交接.md`、`docs/README.md`、`docs/specs/README.md` | 历史验收归档 | 后端 `api` 组、`ruff`、OpenAPI、前端全量、lint、typecheck、format、design:check、build 和 8765 走查通过 |

## 接口与行为

### 启动预览

`GET /api/workbench/tasks/{node_id}/start-preview?rule_version={version}`

- `rule.task_version`：本次运行使用的版本；`rule.current_version`：任务当前规则。
- `rule.is_current`、`rule.historical`、`rule.status`、`rule.validation_status`。
- `requires_historical_ack` 和 `acknowledge.historical_rule` 标记是否需要历史规则确认。
- 历史规则额外产生 `HISTORICAL_RULE` 警告（`requires_ack=true`），该分支不再重复产生 `STALE_RULE`。
- 未知版本以 `RULE_NOT_FOUND` 阻断，候选／已拒绝／已停用以 `RULE_STATUS` 阻断；两者都不再重复报“任务还没有规则”。
- 活跃运行、规则文件缺失、哈希不一致、市场不一致、有头浏览器限制等既有门禁继续生效。

### 启动

`POST /api/workbench/tasks/{node_id}/start`

```json
{
  "rule_version": "2026.12.05-2",
  "acknowledge_historical": true
}
```

- 只允许 `active`／`superseded`；未知版本 404 `RULE_NOT_FOUND`；其他状态 409 `RULE_STATUS`。
- 未确认历史规则时返回 409 `HISTORICAL_RULE_ACK_REQUIRED`，并在错误详情带回完整预览。
- 运行按所选版本的文件、哈希和规则包构建；`plan_version` 与 `rule_sha256` 记录快照版本。
- `task.input.rule_version_override` 与 `rule_version_override_reason="historical_rule_run"` 标记这次运行的来源。
- 任务定义指针不改；`request_json` 同时记录 `rule_version`（本次）和 `current_rule_version`（当时的任务当前规则）。
- 结果有效性和任务当前数据沿用现有比较逻辑，自动成为 `STALE_RULE`。

### 数据维护

`GET /api/workbench/nodes/{node_id}/cleanup-preview`、`POST /api/workbench/nodes/{node_id}/cleanup` 继续复用，不新增接口。

- `WorkbenchCleanupDialog` 新增 `allowDeleteTask`，默认 `true`。
- 任务详情传 `false`：不渲染“删除任务及全部数据”和“移出任务树”，说明文字改为“不会删除任务本身。删除任务请从工作台任务树进入。”
- 逻辑清空继续使用 `POST /api/workbench/tasks/{node_id}/data/clear`。

## AC

| 编号 | 场景 | 判据 |
| --- | --- | --- |
| AC-01 | 历史规则预览 | 版本行“用此版本运行”打开预览；预览显示本次运行规则与任务当前规则；`is_current=false`、`historical=true` |
| AC-02 | 历史规则确认 | 未确认时启动按钮禁用，后端返回 409 `HISTORICAL_RULE_ACK_REQUIRED`；确认后返回 202 |
| AC-03 | 运行快照 | 运行 `plan_version`、`rule_sha256`、`rule_path` 指向所选版本；`rule_version_override` 标记存在 |
| AC-04 | 当前规则不变 | 历史规则启动后任务 `rule_version` 不变 |
| AC-05 | 结果过期 | 历史规则运行完成后任务数据 `validity=STALE_RULE`，`stale_export_run_id` 指向该运行 |
| AC-06 | 状态门禁 | 候选、已拒绝、已停用、未知版本在预览中阻断并给原因；启动接口对应返回 409／404 |
| AC-07 | 当前版本语义 | 用当前版本请求预览视为普通运行，不需要历史确认；版本行当前版本不显示“用此版本运行” |
| AC-08 | 数据维护卡 | 数据页签数据维护卡并列显示两种清理，各自一句语义说明和入口按钮 |
| AC-09 | 清理对话框约束 | 任务详情打开清理对话框时无“删除任务及全部数据”和“移出任务树”，有“不会删除任务本身”说明 |
| AC-10 | 回归 | 普通启动、样本启动、定向补采、任务树清理、工作台批量启动不受影响 |
| AC-11 | 响应式 | 数据维护卡在窄屏单列堆叠；规则页签 390／320 无页面级横向溢出 |
| AC-12 | 证据 | 后端 `api` 组、`ruff`、OpenAPI 快照、前端全量测试、lint、typecheck、format、build 和 8765 走查通过 |

## 验证

实际执行（2026-12-06）：

- 后端 `api` 组 268 项通过（exit=0），含新增历史规则预览／启动／门禁用例；`ruff check app` 通过；OpenAPI 快照已重生成。
- 前端 90 个测试文件 582 项通过（`--maxWorkers=2`）；lint、typecheck、format、`design:check`、build 通过。
- 8765 重启后用 `n-ff444e03c9a6` 走查：`start-preview?rule_version=2026.12.05-2` 返回本次运行版本、任务当前版本 `2026.12.05-5`、`historical=true`、`requires_historical_ack=true`，`HISTORICAL_RULE` 与 `FORMAL_UNLIMITED` 均要求确认，`RUN_ACTIVE` 阻断启动；未知版本只报一条 `RULE_NOT_FOUND`；候选／已拒绝版本报 `RULE_STATUS`。
- 规则页签版本行显示“用此版本运行”，当前版本只显示“查看源码”；点击历史版本打开启动预览，显示“本次运行规则”和“任务当前规则”，两个确认位未勾选时“开始采集”禁用。
- 数据页签数据维护卡显示两种清理；打开清理对话框后没有删除任务和移出任务树，说明为“不会删除任务本身”，暂停运行仍按 `RUN_ACTIVE` 阻断清理。
- 390／320 规则页签卡片与数据维护卡无页面级横向溢出，窄屏按钮高度 40px；控制台 0 项目错误。
- 未真实启动历史规则运行或执行清理（当前任务有暂停运行，会触发 `RUN_ACTIVE`）；这两条路径由后端测试覆盖。

## 风险与回退

- 历史规则运行误当作最新交付：预览强制确认，结果和任务数据自动标记 `STALE_RULE`。
- 旧客户端不传 `rule_version`：行为不变，仍使用任务当前规则。
- 清理对话框 `allowDeleteTask` 默认 `true`，工作台原入口不受影响；任务详情不传时按可删除处理，需在调用处显式传 `false`。

## 关联文档

- [规则版本选择与任务数据维护设计](../119-规则版本选择与任务数据维护设计.md)
- [SPEC-119：规则版本页签与版本切换](SPEC-119.md)
- [任务即规则与任务数据简化设计](../117-任务即规则与任务数据简化设计.md)
- [数据清理、规则变更与结果隔离设计](../55-数据清理与规则变更设计.md)
