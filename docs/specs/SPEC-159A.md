---
title: P1-A 操作回执与失败反馈
spec_id: SPEC-159A
document_type: spec
status: verified
owner: OpenCode
design: ../137-工作台采集进度与操作反馈改进计划.md
updated: 2026-12-20
---

# SPEC-159A P1-A 操作回执与失败反馈

首项。范围为工作台的单次暂停、继续、取消，以及已有的两种批量暂停入口。依据[状态契约](../09-任务状态与计数契约.md)。保留原有确认步骤和可用操作。预算耗尽后的“续采”、启动新运行、归档和 Agent 构建控制不在本项。

## 任务与边界

按[派发顺序](../137-工作台采集进度与操作反馈改进计划.md#如何派发)确认授权和依赖。表内 `W/` 表示 `app/frontend/src/features/workbench/`，`L/` 表示 `app/frontend/src/lib/`。表内尚不存在的文件可按需创建。

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 拆开受理与回读 | OpenCode | IMPLEMENTED | `L/apiTasks.ts`、`L/api.ts`、`L/apiTypes.ts`、`L/api.test.ts` |
| T2 工作台交互与回归 | OpenCode | IMPLEMENTED | `W/WorkbenchPage.tsx`、`W/workbenchRecentColumns.tsx`、`W/workbenchMenus.tsx`、`W/useWorkbenchControl.ts`、`W/workbenchLive.ts`、`W/workbenchPageFixtures.ts`、`W/WorkbenchPage.recent.test.tsx`、`W/WorkbenchPage.control.test.tsx`、`W/workbenchLive.test.ts`、`experiments/perf/p1_control.py` |
| T3 证据与取舍 | OpenCode | IMPLEMENTED | `docs/specs/SPEC-159A.md` |

## 验收

- **A-1** 单次操作先显示提交中或更快的真实回执。对同一个运行防止重复提交，另一个运行仍能操作。键盘、菜单和行按钮一致，切换选中项不把回执贴到新任务，只读模式不发 POST。
- **A-2** 对运行中任务暂停，返回 `PAUSING` 显示暂停中，直到 `PAUSED` 才能提示已暂停。若回执直接为 `PAUSED` 则直接展示。继续返回 `QUEUED` 显示已排队，`RUNNING` 才显示运行中。取消按 `CANCELLING` 或 `CANCELLED` 显示，不提前宣告结束。重复操作按实际回执处理。
- **A-3** 阻塞详情或树刷新时，已校验的 202 回执仍及时反映在可见行、摘要和提示。随后 GET 503 显示“已受理，状态待确认”，恢复成功后清除提示。明确拒绝如 409 显示原因并校准。POST 超时或回执缺字段、ID 不符时标明结果未确认，先查状态，不自动重发。
- **A-4** 让操作前发出的旧状态请求在受理后返回，且时间戳相同。旧响应不得覆盖受理结果，较新的真实终态也不得被晚到的回执覆盖。阶段跳过中间态仍可收敛。
- **A-5** 分别验证“暂停运行中”和“暂停所选”。混入一个成功、一个明确拒绝和一个响应丢失的运行，按实际结果分别汇总，保留可定位的失败项。避免因一项失败漏刷新成功项。核对批量目标和接口分页上限，不能把未尝试的任务计入成功。

## 验证与回退

先在 `WorkbenchPage.tsx` 的 `controlTask`、`pauseAllRunning`、`pauseSelected` 记录请求顺序。建议增加返回受理结果的客户端入口，复用原有请求封装，为仍需要 `TaskSummary` 的调用方保留兼容接口。禁止伪造完整摘要或用客户端推测最终状态。按[定向入口](../137-工作台采集进度与操作反馈改进计划.md#定向测试入口)跑 A 和新增用例，补 `TasksPage.test.tsx`、`TaskDetailPage.test.tsx`。用 Chromium 和临时账本走正常暂停恢复及仅回读失败两条链路，附点击、回执和呈现时间。出现状态误报或兼容性回归时撤回本项客户端和页面改动，保留复现证据。

## 验证记录

> 按[分计划已登记的验收结论](../137-工作台采集进度与操作反馈改进计划.md#当前结论与下一轮)，2026-12-20 项目方已验收本项。操作回执与状态核对，后续乱序与 504 处理见 [160](SPEC-160.md)。下文保留当时的测量环境与边界。

基线与候选均为本机 Windows、Python 3.13.13、Node 24.14.1、Chromium（Patchright 内置）、临时 SQLite 账本与回环合成站点。基线按 `6967de5`（提交 `6967de5ab20d1d3e583cc206fab8e30f12382ac3`）构建的前端运行；候选为本次工作区改动构建（`app/frontend/dist/index.html` SHA-256 见证据 `summary.json`）。原始时间线和请求日志在仓库外 `C:/repos/ai-ecom-crawler-evidence/experiments/perf/p1-control-20261220/runs/{baseline,candidate-159a}/`。

### 复跑入口

```powershell
cd app/frontend
npm run build
cd ../..
python -m uv run --project app --extra dev --frozen --no-sync `
  python experiments/perf/p1_control.py `
  --evidence-dir /path/to/ai-ecom-crawler-evidence/experiments/perf/p1-control-20261220 `
  --run-label candidate-159a
```

脚本只使用临时账本、回环商品站和临时端口，结束后回收服务、浏览器与临时目录；证据目录须在仓库外。时间线使用浏览器 `performance.timeOrigin + performance.now()` 与本机系统时钟请求事件对齐，误差约数毫秒；请求往返与 DOM 帧级变更分开记录。

### 逐项验收

| AC 与场景 | 输入、前后版本与命令 | 独立预期 | 观察值、样本量和代价 | 证据位置与判定 |
| --- | --- | --- | --- | --- |
| A-1 点击反馈、同运行防重、跨运行、菜单/只读 | `WorkbenchPage.control.test.tsx`（单次暂停延迟响应、两个运行、右键菜单、只读）与 `p1_control.py` 的 `normal`/`resume-queued` | 点击即见提交中，同运行只有一个 POST，另一运行可操作；菜单与行按钮同源；只读无 POST | 单测：同运行 POST=1、另一运行 POST=1、只读 POST=0；浏览器 `normal` 点击→提交中 9.2 ms（暂停）／13.3 ms（继续），`resume-queued` 8.0 ms；基线均为空（无提交中反馈） | 复跑脚本与 `runs/candidate-159a/{normal,resume-queued}.json`；单测通过 |
| A-2 回执阶段与文案 | `WorkbenchPage.control.test.tsx`（PAUSING→PAUSED、直返 PAUSED、QUEUED 继续、CANCELLING）与 `p1_control.py` | PAUSING 显示暂停中，PAUSED 才显示已暂停；继续 QUEUED 显示“已排队，等待执行”，RUNNING 才显示运行中；取消不提前宣告结束 | 单测覆盖四类回执；浏览器 `normal` 暂停先显示“暂停中”，约 2.03 秒后轮询显示“已暂停”；继续回执 13.1 ms 内显示“排队中”并提示“已排队，等待执行”，约 2.05 秒后显示“运行中”；`resume-queued` 回执 9.36 ms 呈现在 DOM，提示“已受理继续：已排队，等待执行。”；基线该场景提示“运行已继续。” | 单测与 `normal.json`、`resume-queued.json`；单测通过，浏览器链路通过 |
| A-3 阻塞回读、409、超时/无效回执 | `api.test.ts` 回执校验与超时、`WorkbenchPage.control.test.tsx` 503/409/丢响应/ID 不符、`p1_control.py` 的 `readback-fail` | 202 已校验即反映在行/摘要/提示；随后 GET 503 显示“已受理，状态待确认”，恢复清除提示；409 显示原因并校准；超时/缺字段/ID 不符标明未确认、只查状态不重发 | 503 单测 POST=1、无“操作失败”提示、刷新恢复后提示消失；浏览器 `readback-fail` 点击→提交中 10.8 ms、回执→行 10.93 ms，503 期间提示含“已受理，状态待确认”，恢复快照 `notice=[]`，账本 `PAUSED`；409 单测校准查询增加且行保持运行中；丢响应/ID 不符单测 POST 始终为 1、GET 核对状态后提示清除；超时单测 1 次请求后 `unconfirmed` | 单测通过；`runs/baseline/readback-fail.json` 为“操作失败：详情暂时不可用”，候选 `runs/candidate-159a/readback-fail.json` 见 `notice_shown=true`、`notice_after_recovery=[]` |
| A-4 乱序、同秒时间戳、终态保护与阶段跳过 | `WorkbenchPage.control.test.tsx`（延迟旧最近响应同时间戳、提交中刷新终态后晚到回执、PAUSING 跳到 CANCELLED） | 旧响应不覆盖受理结果；较新终态不被晚到回执覆盖；跳过中间态收敛 | 三类用例通过；延迟旧响应返回后行保持“暂停中”；晚到 PAUSING 回执到达时行保持“完成”；PAUSING 后跳转“已取消”并清除暂停提示 | `WorkbenchPage.control.test.tsx`；单测通过 |
| A-5 批量目标、分页与混合结果 | `useWorkbenchControl` 的 `collectRunningTaskIds` 分页单测、`WorkbenchPage.control.test.tsx` 两种入口混合结果、`p1_control.py` 的 `bulk-running`/`bulk-selected` | 成功/拒绝/丢失分别汇总并保留可定位失败项；成功项不因其他失败漏刷新；分页取全且未尝试不计成功 | 分页单测 205 个 ID 分两批（limit=200，offset 0/200）无重复；两入口单测均报告 1 受理／1 未受理（web-2 原因）／1 未确认（web-3），POST 各 1 次且成功项刷新；浏览器两入口均得到“已受理暂停 1 个运行；未受理 1 个（…）；结果未确认 1 个（…）”，成功项账本 `PAUSING`，监听页失败项可定位；基线仅“已请求暂停 1 个运行，部分失败。”或整批“批量暂停失败：Failed to fetch”，成功项未刷新 | 单测与 `bulk-running.json`、`bulk-selected.json`；单测与浏览器链路通过 |

### 改动与兼容性

- `lib/apiTasks.ts` 新增 `requestTaskControl`：校验 202 回执的 `accepted/task_id/state/archived_at`，区分显式拒绝、未确认与超时（10 秒，不自动重发），不伪造 `TaskSummary`，也不在客户端入口内回读详情；原有 `startTask/pauseTask/resumeTask/cancelTask/archiveTask/restoreTask` 仍按原顺序 POST 后 GET 摘要，`TasksPage`、`TaskDetailPage` 回归通过。
- `useWorkbenchControl.ts` 按 `task_id` 维护提交中/受理/未确认/拒绝记录与本机请求序号；受理时取消旧查询并刷新，后台补读详情，失败转为“状态待确认”，后续成功读取清除提示。`WorkbenchPage.tsx` 用同一记录驱动行、摘要、树状态与通知条；批量入口共用同一处理并分页取全运行中任务。
- 定向验证：`npm test -- src/features/workbench/WorkbenchPage.control.test.tsx src/features/workbench/WorkbenchPage.recent.test.tsx src/features/workbench/workbenchLive.test.ts src/lib/api.test.ts src/features/tasks/TasksPage.test.tsx src/features/tasks/TaskDetailPage.test.tsx`，96 项通过；`npm run lint`、`npm run typecheck`、`npm run design:check`、`npm run format:check`、`npm run build` 通过。未运行后端全量（本项未改后端）。

### 未验证范围与回退

- 未测真实网络延迟、真实站点暂停耗时、慢磁盘和网关切网；浏览器样本为单次本机回环（点击/回执延迟样本量 1，不声明 P95）。全量前端测试与真实 8765 入口验收留待合并收口或独立评审。
- 若出现状态误报或兼容性回归，回退本项客户端与工作台页面改动，保留 `experiments/perf/p1_control.py` 与上述复现证据即可；无数据库、后端或规则迁移。
