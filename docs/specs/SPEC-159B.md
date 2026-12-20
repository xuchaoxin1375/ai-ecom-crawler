---
title: P1-B 工作台共享采集进度
spec_id: SPEC-159B
document_type: spec
status: draft
owner: 待派发
design: ../137-工作台采集进度与操作反馈改进计划.md
updated: 2026-12-20
---

# SPEC-159B P1-B 工作台共享采集进度

依赖 [A](SPEC-159A.md) 合入。沿用现有批量接口和计数契约，解决同一次运行在任务树、最近运行及选中运行摘要的重复数字不一致。保留各区独有字段。本项不提速定时器，不改变商品列表分页和运行日志。

## 任务与边界

按[派发顺序](../137-工作台采集进度与操作反馈改进计划.md#如何派发)确认授权和依赖。表内 `W/` 表示 `app/frontend/src/features/workbench/`，`L/` 表示 `app/frontend/src/lib/`。表内尚不存在的文件可按需创建。

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 统一进度选择和合并 | 待派发 | PLANNED | `W/WorkbenchPage.tsx`、`W/workbenchLive.ts`、`W/useWorkbenchProgress.ts`、`W/workbenchPageModel.ts`、`W/workbenchTreeRow.tsx`、`W/workbenchRecentColumns.tsx`、`W/WorkbenchSummaryParts.tsx`、`W/WorkbenchRunTabPanels.tsx`、`L/apiWorkbench.ts`、`L/apiTypes.ts` |
| T2 夹具与回归 | 待派发 | PLANNED | `W/workbenchPageFixtures.ts`、`W/workbenchLive.test.ts`、`W/WorkbenchPage.tree.test.tsx`、`W/WorkbenchPage.recent.test.tsx`、`W/WorkbenchPage.progress.test.tsx`、`W/useWorkbenchProgress.test.tsx`、`L/api.test.ts`、`experiments/perf/p1_progress.py` |
| T3 证据与取舍 | 待派发 | PLANNED | `docs/specs/SPEC-159B.md` |

## 验收

- **B-1** 从 0/2 开始，新增一件已完成商品后，单次采样使树、最近列表和可见摘要中对应计数共同变为 1/3。再追加候选，分母增大时百分比可下降。覆盖候选为零、无分母、失败及排除项。固定输入按[计数契约](../09-任务状态与计数契约.md)人工列期望值，不调用待测合并函数生成期望。
- **B-2** 以 `task_id` 去重，合并展开或搜索命中的树节点、当前列表及选中项的实际需求。切换选择、隐藏树、折叠分支、分页或退出筛选时移除无消费者的 ID。其他区域仍可见时继续更新。101 个符合条件的 ID 分批，每批不超过 100，同一轮不重复读同一运行。
- **B-3** 拒绝更旧的树或进度批次。延迟旧列表响应、同秒暂停恢复、同节点启动新运行、正式与样本交错时均不串数。用两个相反的响应顺序验证。保留速度、请求数、规则、操作权限、目录汇总和分页。
- **B-4** 进度接口缺项、失败或部分批次超时时保留最后可信结果并按需校准。最近列表中无节点关联的运行仍能刷新。暂停、取消和自然结束后读回真实计数及可用操作，停止活跃采样。刷新页面后结果与独立读取一致。

## 验证与回退

沿 `progressIds`、`mergeWorkbenchProgress`、`mergeWorkbenchRecent` 和 `selectedRecent` 跟踪展示来源。用同一份采样向各视图派生数据，避免循环依赖或几处分别维护一套计数。跑[定向入口](../137-工作台采集进度与操作反馈改进计划.md#定向测试入口)的 B、最近列表与新增用例。Chromium 同屏记录首轮、计数改变、切换运行与终态，附请求 ID 集合及独立账本对照。出现串数、终态回退或读放大时撤回本项合并逻辑，保留 A。

## 验证记录

待执行。按[交付与评审](../137-工作台采集进度与操作反馈改进计划.md#交付与评审)逐条填写，附[复测记录](../137-工作台采集进度与操作反馈改进计划.md#复测与记录)和未验证范围。
