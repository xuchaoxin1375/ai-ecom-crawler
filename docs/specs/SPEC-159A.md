---
title: P1-A 操作回执与失败反馈
spec_id: SPEC-159A
document_type: spec
status: draft
owner: 待派发
design: ../137-工作台采集进度与操作反馈改进计划.md
updated: 2026-12-20
---

# SPEC-159A P1-A 操作回执与失败反馈

首项。范围为工作台的单次暂停、继续、取消，以及已有的两种批量暂停入口。依据[状态契约](../09-任务状态与计数契约.md)。保留原有确认步骤和可用操作。预算耗尽后的“续采”、启动新运行、归档和 Agent 构建控制不在本项。

## 任务与边界

按[派发顺序](../137-工作台采集进度与操作反馈改进计划.md#如何派发)确认授权和依赖。表内 `W/` 表示 `app/frontend/src/features/workbench/`，`L/` 表示 `app/frontend/src/lib/`。表内尚不存在的文件可按需创建。

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 拆开受理与回读 | 待派发 | PLANNED | `L/apiTasks.ts`、`L/api.ts`、`L/apiTypes.ts`、`L/api.test.ts` |
| T2 工作台交互与回归 | 待派发 | PLANNED | `W/WorkbenchPage.tsx`、`W/workbenchRecentColumns.tsx`、`W/workbenchMenus.tsx`、`W/useWorkbenchControl.ts`、`W/workbenchLive.ts`、`W/workbenchPageFixtures.ts`、`W/WorkbenchPage.recent.test.tsx`、`W/WorkbenchPage.control.test.tsx`、`W/workbenchLive.test.ts`、`experiments/perf/p1_control.py` |
| T3 证据与取舍 | 待派发 | PLANNED | `docs/specs/SPEC-159A.md` |

## 验收

- **A-1** 单次操作先显示提交中或更快的真实回执。对同一个运行防止重复提交，另一个运行仍能操作。键盘、菜单和行按钮一致，切换选中项不把回执贴到新任务，只读模式不发 POST。
- **A-2** 对运行中任务暂停，返回 `PAUSING` 显示暂停中，直到 `PAUSED` 才能提示已暂停。若回执直接为 `PAUSED` 则直接展示。继续返回 `QUEUED` 显示已排队，`RUNNING` 才显示运行中。取消按 `CANCELLING` 或 `CANCELLED` 显示，不提前宣告结束。重复操作按实际回执处理。
- **A-3** 阻塞详情或树刷新时，已校验的 202 回执仍及时反映在可见行、摘要和提示。随后 GET 503 显示“已受理，状态待确认”，恢复成功后清除提示。明确拒绝如 409 显示原因并校准。POST 超时或回执缺字段、ID 不符时标明结果未确认，先查状态，不自动重发。
- **A-4** 让操作前发出的旧状态请求在受理后返回，且时间戳相同。旧响应不得覆盖受理结果，较新的真实终态也不得被晚到的回执覆盖。阶段跳过中间态仍可收敛。
- **A-5** 分别验证“暂停运行中”和“暂停所选”。混入一个成功、一个明确拒绝和一个响应丢失的运行，按实际结果分别汇总，保留可定位的失败项。避免因一项失败漏刷新成功项。核对批量目标和接口分页上限，不能把未尝试的任务计入成功。

## 验证与回退

先在 `WorkbenchPage.tsx` 的 `controlTask`、`pauseAllRunning`、`pauseSelected` 记录请求顺序。建议增加返回受理结果的客户端入口，复用原有请求封装，为仍需要 `TaskSummary` 的调用方保留兼容接口。禁止伪造完整摘要或用客户端推测最终状态。按[定向入口](../137-工作台采集进度与操作反馈改进计划.md#定向测试入口)跑 A 和新增用例，补 `TasksPage.test.tsx`、`TaskDetailPage.test.tsx`。用 Chromium 和临时账本走正常暂停恢复及仅回读失败两条链路，附点击、回执和呈现时间。出现状态误报或兼容性回归时撤回本项客户端和页面改动，保留复现证据。

## 验证记录

待执行。按[交付与评审](../137-工作台采集进度与操作反馈改进计划.md#交付与评审)逐条填写，附[复测记录](../137-工作台采集进度与操作反馈改进计划.md#复测与记录)和未验证范围。
