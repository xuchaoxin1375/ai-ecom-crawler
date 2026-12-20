---
title: P1-B 工作台共享采集进度
spec_id: SPEC-159B
document_type: spec
status: verified
owner: OpenCode
design: ../137-工作台采集进度与操作反馈改进计划.md
updated: 2026-12-20
---

# SPEC-159B P1-B 工作台共享采集进度

依赖 [A](SPEC-159A.md) 合入。沿用现有批量接口和计数契约，解决同一次运行在任务树、最近运行及选中运行摘要的重复数字不一致。保留各区独有字段。本项不提速定时器，不改变商品列表分页和运行日志。

## 任务与边界

按[派发顺序](../137-工作台采集进度与操作反馈改进计划.md#如何派发)确认授权和依赖。表内 `W/` 表示 `app/frontend/src/features/workbench/`，`L/` 表示 `app/frontend/src/lib/`。表内尚不存在的文件可按需创建。

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 统一进度选择和合并 | OpenCode | IMPLEMENTED | `W/WorkbenchPage.tsx`、`W/workbenchLive.ts`、`W/useWorkbenchProgress.ts`、`W/workbenchPageModel.ts`、`W/workbenchTreeRow.tsx`、`W/workbenchRecentColumns.tsx`、`W/WorkbenchSummaryParts.tsx`、`W/WorkbenchRunTabPanels.tsx`、`L/apiWorkbench.ts`、`L/apiTypes.ts` |
| T2 夹具与回归 | OpenCode | IMPLEMENTED | `W/workbenchPageFixtures.ts`、`W/workbenchLive.test.ts`、`W/WorkbenchPage.tree.test.tsx`、`W/WorkbenchPage.recent.test.tsx`、`W/WorkbenchPage.progress.test.tsx`、`W/useWorkbenchProgress.test.tsx`、`L/api.test.ts`、`experiments/perf/p1_progress.py` |
| T3 证据与取舍 | OpenCode | IMPLEMENTED | `docs/specs/SPEC-159B.md` |

## 验收

- **B-1** 从 0/2 开始，新增一件已完成商品后，单次采样使树、最近列表和可见摘要中对应计数共同变为 1/3。再追加候选，分母增大时百分比可下降。覆盖候选为零、无分母、失败及排除项。固定输入按[计数契约](../09-任务状态与计数契约.md)人工列期望值，不调用待测合并函数生成期望。
- **B-2** 以 `task_id` 去重，合并展开或搜索命中的树节点、当前列表及选中项的实际需求。切换选择、隐藏树、折叠分支、分页或退出筛选时移除无消费者的 ID。其他区域仍可见时继续更新。101 个符合条件的 ID 分批，每批不超过 100，同一轮不重复读同一运行。
- **B-3** 拒绝更旧的树或进度批次。延迟旧列表响应、同秒暂停恢复、同节点启动新运行、正式与样本交错时均不串数。用两个相反的响应顺序验证。保留速度、请求数、规则、操作权限、目录汇总和分页。
- **B-4** 进度接口缺项、失败或部分批次超时时保留最后可信结果并按需校准。最近列表中无节点关联的运行仍能刷新。暂停、取消和自然结束后读回真实计数及可用操作，停止活跃采样。刷新页面后结果与独立读取一致。

## 验证与回退

沿 `progressIds`、`mergeWorkbenchProgress`、`mergeWorkbenchRecent` 和 `selectedRecent` 跟踪展示来源。用同一份采样向各视图派生数据，避免循环依赖或几处分别维护一套计数。跑[定向入口](../137-工作台采集进度与操作反馈改进计划.md#定向测试入口)的 B、最近列表与新增用例。Chromium 同屏记录首轮、计数改变、切换运行与终态，附请求 ID 集合及独立账本对照。出现串数、终态回退或读放大时撤回本项合并逻辑，保留 A。

## 验证记录

> 按[分计划已登记的验收结论](../137-工作台采集进度与操作反馈改进计划.md#当前结论与下一轮)，2026-12-20 项目方已验收本项。统一树、最近运行和摘要的进度，后续复核见 [160](SPEC-160.md)。下文保留当时的测量环境与边界。

基线为 A 提交 `0879e44`（`0879e447faa65e02c994b072ce50ac825522b70d`）的前端构建，候选为本次工作区改动构建（`app/frontend/dist/index.html` SHA-256 `0158c40c42eb1f045b01d59ec3872485f42f967fc7e348b3f3dc4b61e28ab863`，见 `summary.json`）。环境为 Windows、Python 3.13.13、Node 24.14.1、Patchright Chromium、临时 SQLite 账本和回环合成站点。原始快照、请求日志与独立 GET 对照保存在仓库外 `C:/repos/ai-ecom-crawler-evidence/experiments/perf/p1-progress-20261220/runs/{baseline,candidate-159b}/`。

### 复跑入口

```powershell
cd app/frontend
npm run build
cd ../..
python -m uv run --project app --extra dev --frozen --no-sync `
  python experiments/perf/p1_progress.py `
  --evidence-dir /path/to/ai-ecom-crawler-evidence/experiments/perf/p1-progress-20261220 `
  --run-label candidate-159b `
  --append-candidate
```

脚本只使用临时账本、回环商品站和临时端口，结束后回收服务、浏览器与临时目录；证据目录须在仓库外。默认运行 `progress-sync` 和 `switch-terminal` 两个场景；`progress-sync` 记录首轮 0/2、新增一件已完成商品后的首次共同 1/3、请求 ID 集合和独立账本；`switch-terminal` 记录切换另一个运行的摘要、首运行自然结束后真实计数与去除终态 ID 后的进度请求。`--append-candidate` 在独立浏览器会话中补记追加候选后的 1/4 与刷新一致性。

### 逐项验收

| AC 与场景 | 输入、前后版本与命令 | 独立预期 | 观察值、样本量和代价 | 证据位置与判定 |
| --- | --- | --- | --- | --- |
| B-1 同采样共同更新与计数边界 | `workbenchLive.test.ts` 的 B-1 用例（固定 0/2→1/3→追加候选 1/4 手算期望；零候选、无分母、失败/排除项）、`WorkbenchPage.progress.test.tsx` 的首个 DOM 用例、`p1_progress.py --scenario progress-sync --append-candidate` | 一次有效采样让树、最近列表和可见摘要同显 1/3（33%），追加候选后降为 25%；零分母不伪造百分比；失败和排除项保留 | 浏览器基线：新增后最近列表 4577.7 ms 先到 1/3，树 9608.9 ms 才到 1/3，摘要无 1/3，302 个不一致快照；候选：树、最近列表、摘要同在 4544.0 ms 变为 1/3，不一致快照 0；`progress-sync` 候选独立账本为 1/3；`--append-candidate` 刷新会话三处均为 1/4（25%），基线摘要无 1/4。DOM 单测 0/2→1/3 同帧断言通过，单测覆盖 0/0、0/缺分母、失败/排除及分母增大回落 | `runs/{baseline,candidate-159b}/progress-sync.json`、`runs/candidate-159b/summary.json`；单测通过，浏览器同步通过。单轮回环样本，不声明 P95 |
| B-2 需求收集、去重与按批请求 | `workbenchLive.test.ts` 的 B-2 选择器用例（折叠、搜索命中、隐藏树、选中/筛选、重复 ID、101 个 ID）；`api.test.ts` 的 101 ID 分批用例；`WorkbenchPage.progress.test.tsx` 的 B-2 用例 | 树展开/搜索节点、当前最近列表和选中项的活跃 ID 以 `task_id` 去重；无消费者时移除对应 ID 或停用查询；每批 ≤100 且同轮不重复 | 101 个唯一 ID 拆为 100+1 两个请求，共 101 个参数、无重复；DOM 用例初始请求 `["web-1","web-2","web-3"]`，折叠目录后 `["web-3"]`，隐藏树后仍 `["web-3"]`，选中目录并退出筛选后查询停用，清空筛选恢复 `["web-3"]`；折叠/隐藏时其他区域仍继续更新。真实脚本初始进度请求含 `["web-progress-fixture","web-progress-secondary"]` | 单测通过；`runs/candidate-159b/switch-terminal.json` 的 `initial_progress_ids` |
| B-3 顺序保护、跨运行与保留字段 | `workbenchLive.test.ts` 的 B-3 用例（旧树/旧进度、两个相反响应顺序、延迟最近响应、同秒暂停恢复、同节点新运行、正式/样本交错、字段与元数据保留）；`WorkbenchPage.tsx` 的请求序号与旧响应拒绝；既有 `WorkbenchPage.recent.test.tsx`、`WorkbenchPage.control.test.tsx` | 更旧树/进度批次不覆盖新值；两种响应顺序收敛到同一结果；同秒状态冲突保留旧值并请求权威校准；不同运行/正式与样本不串数；速度、请求数、规则、权限、目录汇总、分页保留 | 旧进度 150 被 200 拒绝，旧树采样 100 经进度 200 覆盖为 1/3，新树 300 覆盖旧进度为 2/4；延迟旧最近响应仍为 1/3，较新最近响应 1/4 不被旧进度回写；同采样时间不同计数进入 `conflicts` 并触发校准；旧暂停批次在恢复后不覆盖 RUNNING 1/3；新运行 `web-new` 不被 `web-old` 更新，正式与样本各自更新；请求数 345、22.5/分、规则、权限、目录 `running_count`、列表分页字段保持一致 | `workbenchLive.test.ts`、`WorkbenchPage.progress.test.tsx`、`WorkbenchPage.recent.test.tsx`、`WorkbenchPage.control.test.tsx`；单测通过 |
| B-4 缺项/失败/超时、无节点运行、终态与刷新 | `api.test.ts` 部分批次超时/全失败；`useWorkbenchProgress.test.tsx` 缺项、部分失败、全失败、最近观测和清理；`workbenchLive.test.ts` 无节点最近刷新与终态覆盖保护；`WorkbenchPage.progress.test.tsx` 自然结束及暂停→取消；`p1_progress.py --scenario switch-terminal` | 缺项/失败/部分超时保留最后可信值并按需校准；无节点运行仍能刷新；暂停、取消、自然结束后读回真实计数与操作并停止活跃采样；刷新页面与独立读取一致 | API 101 ID 第二批超时保留第一批且只列失败批次，全失败才拒绝；Hook 在缺项/503/全失败时保留最后值并分别回调 missing/partial/error；无节点运行由最近 1/2→1/3 更新；自然结束最近 1/4、摘要 1/4·25%、树“新建运行”可用，暂停显示继续且终态后再次聚焦不新增进度请求；暂停→取消显示 1/3→2/4 与新建运行；浏览器切换后摘要为第二运行 0/1、树首运行仍 0/2；首运行 `FINISHED/COMPLETED` 独立账本 1/3，页面摘要 1/3，进度请求 ID 由双运行缩为仅 `web-progress-secondary`；刷新会话 1/4 与独立账本一致 | `api.test.ts`、`useWorkbenchProgress.test.tsx`、`workbenchLive.test.ts`、`WorkbenchPage.progress.test.tsx`；`runs/candidate-159b/switch-terminal.json` 的 `independent`、`terminal_progress_ids`；单测与浏览器链路通过 |

### 改动与兼容性

- `lib/apiWorkbench.ts` 的 `getWorkbenchProgress` 先去重并按 ≤100 分批，每批独立超时（默认 10 秒），用 `allSettled` 语义返回成功批次与失败批次；全部失败才拒绝整轮。原调用方只有工作台，已同步为返回 `batches/requested_task_ids/failed_task_ids/failures/timed_out`。
- 新增 `useWorkbenchProgress.ts` 管理工作台共享进度快照：以 `task_id` 聚合进度批次、当前最近列表与树快照；按请求序号与 `sampled_at_ms` 排序，保留最后可信值；缺项/部分失败/全失败/冲突回调工作台按需校准。工作台只改本项允许文件，未改后端、账本、状态机或计数口径。
- `WorkbenchPage.tsx` 通过 `workbenchProgressTaskIds` 统一收集展开/搜索命中的树节点、当前最近列表和选中运行，树与最近请求加请求序号保护并拒绝迟到的旧响应；进度快照再以纯函数叠加到树、最近列表和选中摘要，保留各区独有字段。`WorkbenchRunSummaryPanel` 增加“进度”和“已排除”摘要，进度条/百分比与树和最近列表同源。
- 定向验证：`npm test -- src/features/workbench/workbenchLive.test.ts src/features/workbench/WorkbenchPage.tree.test.tsx src/features/workbench/WorkbenchPage.recent.test.tsx src/features/workbench/WorkbenchPage.progress.test.tsx src/features/workbench/useWorkbenchProgress.test.tsx src/features/workbench/WorkbenchPage.control.test.tsx src/lib/api.test.ts`，7 个文件 95 项通过；`npm run lint`、`typecheck`、`design:check`、`format:check`、`build` 通过；`ruff check experiments/perf/p1_progress.py` 通过。本项未改后端，未运行后端测试。

### 未验证范围与回退

- 未测真实网络延迟、真实站点长任务、300 节点负载、多标签页或真实 8765 入口；浏览器脚本为单轮隔离样本，不声明 P95。`switch-terminal` 基线产物未单独录制（基线只录制 `progress-sync`），终端/丢响应行为由定向单测和候选浏览器证据覆盖。全量前端测试、C 分层刷新延迟与成本复测、最终 8765 验收待后续切片或独立评审。
- 若出现串数、终态回退或读放大，回退本项前端进度快照、API 分批返回值与页面合并改动，并保留 `experiments/perf/p1_progress.py` 与上述基线证据；无数据库、后端或规则迁移，回退到 A 基线条目 `0879e44` 即可保留操作回执改进。
