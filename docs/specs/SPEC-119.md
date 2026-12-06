---
title: 规则版本页签与版本切换
spec_id: SPEC-119
document_type: spec
status: verified
owner: OpenCode
design: ../119-规则版本选择与任务数据维护设计.md
updated: 2026-12-06
---

# SPEC-119：规则版本页签与版本切换（P0）

> **状态（2026-12-06）**：P0 已验收。本切片只做任务详情规则页签、版本列表/卡片、排序、源码弹窗和“设为当前规则”；按版本启动（P1）和数据维护（P2）已拆到 [SPEC-119B](SPEC-119B.md)。

## 目标

- 任务详情新增「规则」页签，用户能看到当前规则和完整历史版本。
- 版本列表默认使用表格，窄屏首次默认卡片，表格/卡片可切换并持久化。
- 两种视图共享同一排序状态；表格列头可排序，卡片提供等价排序控件。
- 源码不常驻页面，点版本行“源码”打开弹窗。
- 用“切换到指定版本”取代独立“恢复上一版”。

## 非目标

- 不实现“用历史版本启动运行”；该能力属于 P1。
- 不改变任务当前数据口径、运行状态机、规则 schema、构建验证和 worker。
- 不改任务树、运行详情和构建详情的现有入口。
- 不删除 `restore-previous` 后端接口；仅停止前端调用。

## 已确认决策

| 决策 | 采用方案 | 不采用 |
| --- | --- | --- |
| 版本列表位置 | 任务详情「规则」页签 | 只放在抽屉或独立页面 |
| 列表形态 | 表格/卡片共享视图切换，状态持久化 | 仅自动响应式、用户无法保留偏好 |
| 窄屏默认 | 首次无偏好时默认卡片 | 强制横向滚动表格 |
| 排序 | 两种视图共享排序字段和方向 | 卡片视图丢失排序 |
| 源码 | 弹窗查看 | 常驻长 YAML 或跳转页面 |
| 恢复上一版 | 并入“切换到指定版本” | 保留独立按钮和特殊接口调用 |
| 被拒/停用版本 | 禁止切换，只保留审计 | 允许强制运行或切换 |

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 完成判据 |
| --- | --- | --- | --- | --- |
| T-01 版本切换接口 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/src/ecom_crawler/runtime/store.py`、`app/src/ecom_crawler/runtime/models.py`、`app/tests/test_workbench.py`、`app/schemas/openapi.json` | 运行状态机、规则 schema、构建验证 | 新增 `POST /api/workbench/tasks/{node_id}/rule/switch-current`；允许切换到任意 `active`/`superseded` 版本；写 `switch` 审计；活跃运行/构建和状态门禁生效 |
| T-02 规则页签 | OpenCode | `app/frontend/src/features/workbench/WorkbenchTaskDetailPage.tsx`、`WorkbenchTaskRulesTab.tsx`、`RuleSourceDialog.tsx`、`ruleVersions.ts`、`app/frontend/src/features/rules/RuleSourceDialog.tsx`、对应测试 | 任务数据区、CSV 预览、运行详情 | 规则页签显示当前规则、待确认更新、完整版本列表；表格/卡片切换和排序可用 |
| T-03 抽屉收口 | OpenCode | `WorkbenchRuleDrawer.tsx`、`WorkbenchRuleSampleSection.tsx`、对应测试 | 工作台其他入口 | 抽屉不再调用 `restore-previous`；“恢复上一版”改用 `switch-current`；样本验证共用组件 |
| T-04 验证与文档 | OpenCode | 本 spec、设计 119、`docs/117`、`docs/61`、`docs/README.md` | 历史验收归档 | 后端 api 组、ruff、前端全量、lint、typecheck、format、build、文档检查和 8765 走查通过 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）由协调者更新；本切片只改本 spec 和关联设计文档。

## 接口与行为

### 切换到指定版本

`POST /api/workbench/tasks/{node_id}/rule/switch-current`

```json
{
  "request_id": "task-rule-switch-...",
  "rule_version": "2026.12.05-2",
  "expected_current_version": "2026.12.05-5",
  "expected_current_sha256": "...",
  "reason": "从任务详情切换到规则 2026.12.05-2",
  "actor": "local-user"
}
```

- 目标必须属于任务 `rule_id`，状态为 `active` 或 `superseded`。
- 校验文件哈希、包哈希、活跃运行和活跃构建。
- 事务内把旧当前版本标记 `superseded`，目标标记 `active`，更新任务指针，写 `task_rule_activations`，动作 `switch`。
- 不归档候选版本；待确认更新仍然保留。
- 同一 `request_id` 重放返回同一激活记录。
- 目标已是当前版本返回 409 `RULE_ALREADY_CURRENT`。
- 候选、已拒绝和已停用版本返回 409 `RULE_STATUS`。

### 规则页签

- 当前规则卡显示规则身份、当前版本、生效时间和来源构建。
- 待确认更新卡显示目标版本、验证状态、构建时间和来源构建，提供“更新任务规则”。
- 版本列表默认表格；窄屏首次默认卡片；视图选择写入 `ecom.table.workbench-rule-versions.view.v1`。
- 表格使用共享 `DataTable` 的标准表头、排序和列宽偏好；不在页面手写表头。
- 排序字段：版本、状态、验证、生效时间；表格和卡片共享。卡片使用字段选择器和方向按钮，二者同高并组成一个排序控件组。
- 操作列：查看源码、设为当前；被拒/停用/候选/当前版本按规则禁用并给原因。当前版本不显示“设为当前”。
- “当前”只在状态徽标出现一次；查看源码使用带图标和边框的按钮。
- 源码在 `RuleSourceDialog` 中查看，不跳转页面。

## AC

| 编号 | 场景 | 判据 |
| --- | --- | --- |
| AC-01 | 规则页签 | 显示当前规则、待确认更新和完整版本列表；版本号、状态、验证、来源构建、生效时间可读 |
| AC-02 | 视图切换 | 表格/卡片可切换并持久化；窄屏首次默认卡片；页面无横向溢出 |
| AC-03 | 排序共享 | 表格列头和卡片排序控件使用同一排序状态；卡片字段选择器和方向按钮同高并组成一组；切换视图不丢排序 |
| AC-04 | 源码弹窗 | 点版本行“查看源码”打开对应版本 YAML；关闭后回到原页面，不跳转 |
| AC-05 | 切换到指定版本 | 任意 `active` 或 `superseded` 版本可设为当前；旧当前变 `superseded`；写 `switch` 审计；活跃运行/构建时拒绝 |
| AC-06 | 恢复上一版并入切换 | 界面不再出现独立“恢复上一版”；前端不再调用 `restore-previous` |
| AC-07 | 状态门禁 | 候选、已拒绝、已停用、文件缺失、哈希不一致、版本不属于任务时拒绝并给原因 |
| AC-08 | 回归 | 普通新建运行、样本运行、运行详情、任务树清理和 Agent 活动不受影响 |
| AC-09 | 证据 | api 组、ruff、前端全量测试、lint、typecheck、format、build、文档检查和 8765 走查通过 |
| AC-10 | 系统外观 | 规则版本表使用 `DataTable` 标准表头；查看源码和设为当前有可见控件外观；当前状态只出现一次；同一行控件同高 |

## 验证

实际执行（2026-12-06）：

- 后端 `api` 267 项通过；`ruff check app` 通过；OpenAPI 快照已重生成。
- 前端 90 个测试文件 584 项通过（`--maxWorkers=2`）；lint、typecheck、format、build、`design:check` 通过。
- 8765 跑 `n-ff444e03c9a6`：`?view=rules` 显示当前规则和 6 条版本；表格使用 `DataTable`，标准表头实测 40px、14px/500、surface 底，表头底边与首行顶边衔接；卡片排序字段和方向按钮在桌面 32px、触屏 40px 同高；查看源码为带图标和边框的按钮；当前徽标只出现一次；390／320 无页面级横向溢出；控制台 0 项目错误。
- 未执行真实规则切换（当前任务有暂停运行，接口会返回 `TASK_RUN_ACTIVE`）；该门禁由后端测试覆盖。
- 未实现 P1 按版本启动和 P2 数据维护；两者见 [SPEC-119B](SPEC-119B.md)。

## 风险与回退

- 视图状态写入 localStorage 失败时退回默认视图，不阻塞页面。
- 旧客户端继续调用 `restore-previous` 时行为不变；前端不再依赖。
- 切换接口可在前端回退到旧抽屉和恢复按钮；后端保留 `restore-previous`。

## 关联文档

- [规则版本选择与任务数据维护设计](../119-规则版本选择与任务数据维护设计.md)
- [任务即规则与任务数据简化设计](../117-任务即规则与任务数据简化设计.md)
- [工作台规则与修复抽屉设计](../61-工作台规则与修复抽屉设计.md)
- [任务运行与规则版本模型设计](../66-任务运行与规则版本模型设计.md)
