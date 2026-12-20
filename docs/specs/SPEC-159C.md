---
title: P1-C 分层刷新与延迟复测
spec_id: SPEC-159C
document_type: spec
status: draft
owner: 待派发
design: ../137-工作台采集进度与操作反馈改进计划.md
updated: 2026-12-20
---

# SPEC-159C P1-C 分层刷新与延迟复测

依赖 [B](SPEC-159B.md) 合入。先对照 B 的默认周期，再改调度。工作台沿用 TanStack Query，避免另建与其竞争的定时器。保留[已有轮询设计](../116-实时状态刷新与轮询分层设计.md)的非活动页面策略、构建状态和外部启动发现能力。

## 任务与边界

按[派发顺序](../137-工作台采集进度与操作反馈改进计划.md#如何派发)确认授权和依赖。表内 `W/` 表示 `app/frontend/src/features/workbench/`，`L/` 表示 `app/frontend/src/lib/`。表内尚不存在的文件可按需创建。

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 刷新策略 | 待派发 | PLANNED | `W/WorkbenchPage.tsx`、`W/useWorkbenchState.ts`、`W/useWorkbenchProgress.ts`、`W/useWorkbenchControl.ts`、`W/workbenchLive.ts`、`W/workbenchPolling.ts`、`W/WorkbenchTaskDetailPage.tsx`、`L/apiWorkbench.ts` |
| T2 验证与可复跑测量 | 待派发 | PLANNED | `W/workbenchPageFixtures.ts`、`W/useWorkbenchState.test.tsx`、`W/useWorkbenchProgress.test.tsx`、`W/WorkbenchPage.control.test.tsx`、`W/WorkbenchPage.progress.test.tsx`、`W/WorkbenchPage.tree.test.tsx`、`W/WorkbenchPage.recent.test.tsx`、`W/WorkbenchTaskDetailPage.test.tsx`、`W/workbenchPolling.test.ts`、`experiments/perf/p1_workbench.py`、`experiments/perf/README.md` |
| T3 同步现行节奏 | 待派发 | PLANNED | `docs/116-实时状态刷新与轮询分层设计.md` |
| T4 证据与取舍 | 待派发 | PLANNED | `docs/specs/SPEC-159C.md` |

## 验收

- **C-1** 首轮候选为操作受理后每 300～500 ms 确认目标状态，最多持续 3～5 秒。达到预期阶段、进入终态、页面隐藏或卸载时结束。长时间排队或在途未结清时退回常规节奏，保留真实提示。仅加速有关查询，批量操作不能为每个运行创建独立高频循环。
- **C-2** 首轮候选为选中活跃运行约 1 秒、其他可见活跃运行约 2～3 秒。重叠 ID 只取较快一档。空闲保留约 2 秒轻状态，完整树约 30 秒校准。最近列表兼顾未关联运行和独有字段。普通商品提交不触发整树刷新，阶段变化引发的重复刷新要合并。
- **C-3** 同一查询在途时不叠加。连续失败退避至约 5、10、30 秒，取消请求不算失败。页面隐藏停常规刷新，重新可见和联网后立即校准，不能补发积累的定时任务。检查重新挂载、快速切换节点、手动刷新和离线恢复后无重复订阅。
- **C-4** 按[测量口径](../137-工作台采集进度与操作反馈改进计划.md#统一测量口径)复测 A、B，列出目标与观察值。重点验证在途跨越快速窗口、短任务直接结束、外部启动、批量操作和大树。分别报告 `state/progress/tree/recent` 和详情补读的请求成本。若未达标，定位在领取、提交、读取还是渲染，记录是否触发 D 或 E。

## 验证与回退

参数是首轮对照起点，可根据证据调整。跑[定向入口](../137-工作台采集进度与操作反馈改进计划.md#定向测试入口)的 C 和改动相关用例。用可控时钟验调度，用真实浏览器和托管 Worker 验端到端延迟。测量脚本只操作隔离资源。报告一个可复跑命令、干净退出和残留检查。若收益不稳或出现积压、写等待、采集变慢，恢复 B 的刷新周期并更新现行说明。

## 验证记录

待执行。按[交付与评审](../137-工作台采集进度与操作反馈改进计划.md#交付与评审)逐条填写，附[复测记录](../137-工作台采集进度与操作反馈改进计划.md#复测与记录)和未验证范围。
