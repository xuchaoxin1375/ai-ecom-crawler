---
title: P1-C 分层刷新与延迟复测
spec_id: SPEC-159C
document_type: spec
status: verified
owner: OpenCode
design: ../137-工作台采集进度与操作反馈改进计划.md
updated: 2026-12-20
---

# SPEC-159C P1-C 分层刷新与延迟复测

依赖 [B](SPEC-159B.md) 合入。先对照 B 的默认周期，再改调度。工作台沿用 TanStack Query，避免另建与其竞争的定时器。保留[已有轮询设计](../116-实时状态刷新与轮询分层设计.md)的非活动页面策略、构建状态和外部启动发现能力。

## 任务与边界

按[派发顺序](../137-工作台采集进度与操作反馈改进计划.md#如何派发)确认授权和依赖。表内 `W/` 表示 `app/frontend/src/features/workbench/`，`L/` 表示 `app/frontend/src/lib/`。表内尚不存在的文件可按需创建。

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 刷新策略 | OpenCode | IMPLEMENTED | `W/WorkbenchPage.tsx`、`W/useWorkbenchState.ts`、`W/useWorkbenchProgress.ts`、`W/useWorkbenchControl.ts`、`W/workbenchLive.ts`、`W/workbenchPolling.ts`、`W/WorkbenchTaskDetailPage.tsx`、`L/apiWorkbench.ts` |
| T2 验证与可复跑测量 | OpenCode | IMPLEMENTED | `W/workbenchPageFixtures.ts`、`W/useWorkbenchState.test.tsx`、`W/useWorkbenchProgress.test.tsx`、`W/WorkbenchPage.control.test.tsx`、`W/WorkbenchPage.progress.test.tsx`、`W/WorkbenchPage.test.tsx`、`W/WorkbenchPage.tree.test.tsx`、`W/WorkbenchPage.recent.test.tsx`、`W/WorkbenchTaskDetailPage.test.tsx`、`W/workbenchPolling.test.ts`、`experiments/perf/p1_workbench.py`、`experiments/perf/README.md` |
| T3 同步现行节奏 | OpenCode | IMPLEMENTED | `docs/116-实时状态刷新与轮询分层设计.md` |
| T4 证据与取舍 | OpenCode | IMPLEMENTED | `docs/specs/SPEC-159C.md` |

## 验收

- **C-1** 首轮候选为操作受理后每 300～500 ms 确认目标状态，最多持续 3～5 秒。达到预期阶段、进入终态、页面隐藏或卸载时结束。长时间排队或在途未结清时退回常规节奏，保留真实提示。仅加速有关查询，批量操作不能为每个运行创建独立高频循环。
- **C-2** 首轮候选为选中活跃运行约 1 秒、其他可见活跃运行约 2～3 秒。重叠 ID 只取较快一档。空闲保留约 2 秒轻状态，完整树约 30 秒校准。最近列表兼顾未关联运行和独有字段。普通商品提交不触发整树刷新，阶段变化引发的重复刷新要合并。
- **C-3** 同一查询在途时不叠加。连续失败退避至约 5、10、30 秒，取消请求不算失败。页面隐藏停常规刷新，重新可见和联网后立即校准，不能补发积累的定时任务。检查重新挂载、快速切换节点、手动刷新和离线恢复后无重复订阅。
- **C-4** 按[测量口径](../137-工作台采集进度与操作反馈改进计划.md#统一测量口径)复测 A、B，列出目标与观察值。重点验证在途跨越快速窗口、短任务直接结束、外部启动、批量操作和大树。分别报告 `state/progress/tree/recent` 和详情补读的请求成本。若未达标，定位在领取、提交、读取还是渲染，记录是否触发 D 或 E。

## 验证与回退

参数是首轮对照起点，可根据证据调整。跑[定向入口](../137-工作台采集进度与操作反馈改进计划.md#定向测试入口)的 C 和改动相关用例。用可控时钟验调度，用真实浏览器和托管 Worker 验端到端延迟。测量脚本只操作隔离资源。报告一个可复跑命令、干净退出和残留检查。若收益不稳或出现积压、写等待、采集变慢，恢复 B 的刷新周期并更新现行说明。

## 验证记录

> 按[分计划已登记的验收结论](../137-工作台采集进度与操作反馈改进计划.md#当前结论与下一轮)，2026-12-20 项目方已验收本项。分层轮询，控制操作和持续采集数据见 [161](SPEC-161.md) 与 [163](SPEC-163.md)。下文保留当时的测量环境与边界。

> 2026-12-20 独立复核发现历史运行串数、迟到状态覆盖、计数回退和部分失败重复校准等问题。下列数据保留 C 提交时的测量条件，功能返工及最新边界见 [SPEC-160](SPEC-160.md#验证记录)。点击到 DOM 的间隔包含调度和处理，不能替代数据库提交到绘制的间隔。字节数来自响应体，未计实际传输开销。

### 实现摘要

- `workbenchPolling.ts` 集中定义周期：共享快速确认 400ms、最长 4s；轻状态空闲 2s；选中进度 1s、其他可见进度 2.5s；最近运行活跃 5s/空闲 30s；树与详情校准 30s；运行分析活跃 5s；失败退避 5/10/30s；目标阶段判断与接收回执后的全量/增量校准判定。
- `useWorkbenchState` 接入共享快速截止时间，节点/启用切换重置失败计数；`useWorkbenchProgress` 拆成选中与其他可见两个查询（ID 不重叠），各自失败退避，页面隐藏停轮询，`refetchOnReconnect: "always"`，缺失校准同一集合 10s 冷却；`useWorkbenchControl` 为每个条目记录共享 `fastConfirmUntil`，受理后仅立即校准进度与状态，目标/终态由轻状态确认，拒绝/未确认/直接目标校准相关查询，隐藏时清除快进窗口；`workbenchLive` 让树和最近列表的 `runKey` 对已由回执覆盖的中间阶段不再触发结构读取，进度阶段不一致时跳过计数、同采样计数冲突仍校准。
- `WorkbenchPage` 使用轻状态 + 进度 + 树/最近合并：树 30s、最近活跃 5s/空闲 30s、失败退避、恢复可见/联网立即校准，控制回执叠加在进度叠加之后；`useLayoutEffect` 预选活跃运行避免首屏重复进度请求；`runKey`/最近变化使用 `cancelRefetch: false` 合并在途请求。`WorkbenchTaskDetailPage` 详情 30s 校准，当前运行分析活跃 5s、失败退避并在切换运行 ID 时重置，恢复可见/重连立即校准。
- 未改后端、数据库、任务状态机、采集规则或接口契约；`L/apiWorkbench.ts` 保留 B 的分批与超时实现，本项未再修改。

### 复跑命令与证据

在仓库根目录先构建前端，再运行隔离脚本（`--frontend-dist` 用于基线构建）：

```powershell
cd app/frontend; npm run build; cd ../..
python -m uv run --project app --extra dev --frozen --no-sync `
  python experiments/perf/p1_workbench.py `
  --evidence-dir /path/to/ai-ecom-crawler-evidence/experiments/perf/p1-workbench-20261220 `
  --run-label candidate-r1 --rounds 3 --window-ms 6000
```

- 基线与候选各三轮交错运行：基线 B 提交 `4979783` 在独立临时 worktree 构建（dist `index.html` SHA-256 `0158c40c42eb1f045b01d59ec3872485f42f967fc7e348b3f3dc4b61e28ab863`），候选为当前工作区构建（`bfc1b1509664c875222e23f11816cefb7de89f459ec25ef143d562b0359a9ec2`，Prettier 收尾前后一致）。证据在仓库外 `experiments/perf/p1-workbench-20261220/runs/{baseline,candidate}-r{1,2,3}/`，每份 `summary.json` 记录 meta、dist 哈希、轮数、窗口与逐场景原始 JSON。
- 脚本只使用临时 SQLite 账本、回环夹具、临时端口与临时 Chromium；每场景退出时关闭浏览器、服务与托管 worker 并删除临时目录，`ruff check experiments/perf/p1_workbench.py` 通过。`experiments/perf/README.md` 记录六个场景、时钟校准、主世界可见性模拟和观察边界（`poller_*_to_dom_ms` 是 15ms 独立 HTTP 轮询的观察值，可为负；DOM 采样为下一动画帧读取，不等同 paint）。
- 定向验证：`npm test -- src/features/workbench/workbenchPolling.test.ts src/features/workbench/useWorkbenchState.test.tsx src/features/workbench/useWorkbenchProgress.test.tsx src/features/workbench/WorkbenchPage.control.test.tsx src/features/workbench/WorkbenchPage.progress.test.tsx src/features/workbench/WorkbenchPage.tree.test.tsx src/features/workbench/WorkbenchPage.recent.test.tsx src/features/workbench/WorkbenchTaskDetailPage.test.tsx src/lib/api.test.ts src/features/workbench/workbenchLive.test.ts --testTimeout=20000`，10 个文件 132 项通过；既有 `WorkbenchPage.test.tsx` 的进度请求断言随选中/可见分层拆分为非重叠请求更新，全量 `npm test -- --testTimeout=20000` 125 个文件 855 项通过；`npm run lint`、`typecheck`、`design:check`、`format:check`、`build` 通过；`ruff check experiments/perf/p1_workbench.py`、`ruff check experiments/perf/p1_worker_wakeup.py` 通过。未改后端，未运行后端测试。
- 常驻入口 8765 最终验证（2026-12-20）：`python scripts/serve_dev.py restart` 后健康接口 `status=ok`、`git.dirty=false`、`frontend.index_sha256=bfc1b1509664c875` 与当前构建一致、`mounted=true`；实际打开 `http://127.0.0.1:8765/workbench` 标题与任务目录/最近运行渲染正常，页面仅发出 GET API 请求（无写操作），控制台/页面错误 0，坏响应 0；未向日常账本写入测试数据，`status --scan` 无遗留临时实例。仅做只读走查，未在真实账本上执行控制操作。

### 逐项验收

| AC 与场景 | 输入、前后版本与命令 | 独立预期 | 观察值、样本量和代价 | 证据位置与判定 |
| --- | --- | --- | --- | --- |
| C-1 操作后快速确认与长等待回落 | `workbenchPolling.test.ts`（400ms/4s、目标/终态、共享截止、退避）；`useWorkbenchState.test.tsx`（400ms→2s、节点切换、重挂载）；`WorkbenchPage.control.test.tsx`（共享窗口延长/目标/直接结果/隐藏清除、阶段刷新合并）；`WorkbenchTaskDetailPage.test.tsx`（可见恢复单次刷新）；`p1_workbench.py --scenario phase --rounds 3`、`--scenario batch` | 受理后 300～500ms 确认，最多 3～5s；目标/终态/隐藏/卸载结束；长排队/在途未结清回常规节奏并保留真实提示；批量共享窗口，不按运行建循环 | 候选 phase 9 个样本：点击→暂停中 中位数 34.5ms、最慢 48.3ms；回执→暂停中中位数 16.0ms、最慢 30.1ms；点击→已暂停中位数 463.4ms、最慢 491.3ms（基线 B 2077.2/2085.9ms）；点击→运行中位 465.3ms、最慢 484.2ms（基线 2084.1/2101.0ms）。窗口内确认均 ≤ 1s 目标（n=9，P95 证据不足，列原值/中位数/最慢）。批量 3 轮：共享状态快轮询间隔中位数约 409–412ms，连续 9 次约 3.7s 后回落，末次间隔 2338.9–2375.1ms；账本均 PAUSING，3 条真实提示保留，进度仍按选中 1s/其他 2.5s 分档，无每运行 400ms 循环 | 单测通过；`runs/{baseline,candidate}-r{1,2,3}/phase.json`、`batch.json`。基线 B 无快速窗口（状态间隔约 2.0s）；候选达标 |
| C-2 可见分层、去重与阶段合并 | `useWorkbenchProgress.test.tsx`（选中/其他非重叠 1s 与 2.5s、无叠加、隐藏/恢复/重连、缺失冷却）；`WorkbenchPage.progress.test.tsx`（普通商品提交不刷新树）；`WorkbenchPage.control.test.tsx` 阶段合并用例；`p1_workbench.py --scenario progress/phase/cost/large` | 选中约 1s、其他可见约 2～3s，重叠只取较快档；空闲状态约 2s、树约 30s 校准；最近列表包含未关联运行；普通提交不拉树，阶段变化合并 | 进度 9 个样本：选中中位数 457.6ms、最慢 531.0ms（基线 B 中位数 4966.3ms、最慢 4989.1ms）；其他可见中位数 1914.1ms、最慢 2449.8ms（基线 4946.4/4977.6ms）；进度请求 ID 不重叠（选中 `web-progress-fixture` 1s，其他 `web-progress-secondary` 2.5s）。3 轮 phase 每场树/最近请求 7/7（基线 15～17/21～24），状态请求 13（基线 20～21）；普通商品提交无整树刷新单测通过。300 节点树初始与加载后各 1 次树请求（127,993 字节），进度只含 `web-progress-fixture`，更新中位数 397.5ms（基线 4352.3ms）。活跃 6s 窗口：候选 state 3、progress 8（1972 字节）、recent 1、tree 0，总计 13 次/约 9.55KB；基线 state 3、progress 0（10s 周期未落入窗口）、recent 1、tree 0，总计 5 次/约 7.58KB | 单测通过；`runs/{baseline,candidate}-r{1,2,3}/{progress,phase,cost,large}.json`。选中进度更快但活跃窗口每 6s 多 8 次小进度请求，属预期代价；达标 |
| C-3 不叠加、退避、隐藏/恢复与重连 | `useWorkbenchProgress.test.tsx`（在途不叠加、5/10/30 退避、隐藏 5s 不请求、恢复一次立即请求、`onlineManager` 重连、节点持续缺失冷却）；`useWorkbenchState.test.tsx`（失败退避、隐藏 60s、恢复、节点切换重置、重挂载无重复）；`workbenchPolling.test.ts` 退避与窗口；既有手动刷新回归；`p1_workbench.py --scenario cost` | 同一查询在途不叠加；失败约 5/10/30s；取消不计数；隐藏停常规刷新，恢复/联网立即校准且不补发积压；重挂载、切换节点、手动刷新、离线恢复无重复订阅 | 单测固定时钟确认 400ms→2s、1s/2.5s、5/10/30s、隐藏 5s（状态 60s）零请求、恢复立即 1 次、在途门控 5s 不追加、缺失同集合只校准 1 次；候选与基线隐藏 2.5s 窗口均 0 次请求；恢复首个 API 候选中位数 10.7ms（6.5/10.7/13.4ms），触发树 1、最近 1、状态 1、进度 2、其他 1 共 6 次立即校准；基线恢复 3 次（状态 1、进度 1、其他 1）。候选详情/运行分析恢复可见单测保持 1 次调用 | 单测通过；`runs/candidate-r{1,2,3}/cost.json` 的 `hidden_window`、`visible_restore`。可见性为 CDP 主世界模拟，断网恢复由单测覆盖，非真实切标签页/真实断网；达标 |
| C-4 对照复测 A/B 与专项场景 | 上述三轮交错基线/候选（每份 3 轮、窗口 6000ms）；`phase` 验 A 的回执/阶段反馈，`progress` 验 B 的共享进度，`batch` 验在途跨越快速窗口，`external` 验外部启动与短任务直接结束，`large` 验 300 节点大树；`cost` 验请求成本 | 按统一口径列出目标与观察值；分别报告 `state/progress/tree/recent` 与详情补读成本；若未达标定位领取/提交/读取/渲染并判断是否触发 D/E | 见下表与“成本明细”。点击到阶段显示及进度可见的样本中位数均有改善；外部启动排队行中位数 1484.1ms（基线 1483.7ms），短任务直接结束到行与摘要 `1 / 1` 中位数 1963.7ms（基线 1923.6ms，3/3 摘要一致）；大树仅 1 次树请求，进度更新 397.5ms（基线 4352.3ms）。详情补读在 phase 两侧均为 12 次/约 14.36KB（每轮 4 次），未测 SQLite 写等待、CPU 或持续采集吞吐，无法判断这些指标是否退化；主瓶颈在轮询确认读取而非提交/渲染，未出现触发 D 的新阻塞；E 仍按自身规格评估，C 不引入共享 SSE | `runs/{baseline,candidate}-r{1,2,3}/` 全部 JSON；`experiments/perf/README.md`。P95 证据不足（n=9/3），列逐轮值、中位数与最慢值，性能验收待补证 |

### C-4 对照数据（n<20，P95 证据不足，按原值/中位数/最慢列示）

| 指标 | 基线 B（4979783） | 候选 C | 说明 |
| --- | --- | --- | --- |
| phase 点击→暂停中（ms，n=9） | 46.6, 48.1, 30.7, 29.7, 33.1, 31.9, 46.9, 35.0, 32.8；中位 33.1，最慢 48.1 | 28.9, 35.5, 38.7, 29.7, 48.3, 33.5, 30.4, 36.5, 34.5；中位 34.5，最慢 48.3 | 回执反馈两侧均快 |
| phase 点击→已暂停（ms，n=9） | 2082.5, 2085.9, 129.4, 2060.9, 2081.6, 86.4, 2077.2, 2081.8, 71.1；中位 2077.2，最慢 2085.9 | 461.1, 446.1, 472.3, 444.2, 467.3, 491.3, 450.2, 463.4, 467.4；中位 463.4，最慢 491.3 | 目标确认 ≤1s |
| phase 点击→运行中（ms，n=9） | 2062.9, 2093.3, 2064.0, 2064.3, 2084.1, 2098.5, 2062.7, 2088.0, 2101.0；中位 2084.1，最慢 2101.0 | 463.5, 466.4, 464.7, 465.3, 484.2, 463.2, 462.9, 467.6, 480.3；中位 465.3，最慢 484.2 | 目标确认 ≤1s |
| phase 暂停中/继续排队回执（ms，中位/最慢，n=9） | 7.3/26.8；34.9/48.9 | 16.0/30.1；35.5/51.9 | 差异在毫秒级 |
| phase 整场请求（3 轮/场，n=3 场） | tree 15–17、recent 21–24、state 20–21、progress 7、详情补读 12、总 83–88 | tree 7、recent 7、state 13、progress 8–9、详情补读 12、总 54–55 | 目标阶段才拉树/最近 |
| progress 选中运行更新（ms，n=9） | 4518.9, 4966.3, 4955.9, 4513.0, 4971.6, 4988.4, 4503.5, 4989.1, 4985.4；中位 4966.3，最慢 4989.1 | 457.6, 491.0, 54.8, 528.2, 452.9, 11.9, 531.0, 499.9, 22.6；中位 457.6，最慢 531.0 | 选中档约 1s |
| progress 其他可见更新（ms，n=9） | 4946.4, 4977.6, 4896.7, 4969.8, 4933.6, 4862.6, 4964.6, 4949.0, 4836.2；中位 4946.4，最慢 4977.6 | 1442.7, 1914.1, 2449.8, 1432.6, 1888.8, 2425.8, 1468.3, 1939.2, 2418.3；中位 1914.1，最慢 2449.8 | 其他档约 2.5s |
| progress 场景进度请求数（3 轮/场，n=3 场） | 4, 3, 3 | 12, 13, 13 | 更快档位的请求代价；单次约 247B |
| cost 6s 活跃窗口（n=3 场，每场相同） | state 3/1335B、recent 1/4401B、other 1/~1843B；总 5/7572–7586B | state 3/1335B、progress 8/1972B、recent 1/4401B、other 1/~1842B；总 13/9548–9552B | tree 0；进度请求增加 |
| cost 6s 空闲窗口（n=3 场） | state 3/756B、other 1/~1844B；总 4/2599–2602B | state 3/756B、other 1/~1845B；总 4/2600–2603B | 两侧一致 |
| cost 2.5s 隐藏窗口（n=3 场） | 0 次/0B | 0 次/0B | 隐藏停轮询 |
| cost 恢复可见（n=3 场） | 首个 API 10.3/8.8/14.4ms；启动 3 个请求（state、progress、other） | 首个 API 6.5/10.7/13.4ms；启动 6 个请求（tree、recent、state、progress×2、other） | 恢复立即校准，多一次树/最近校准 |
| batch 状态请求与间隔（n=3 场） | 7 次；间隔 2005.7–2022.4ms | 11 次；9 个快间隔中位 408.8–411.5ms，末次回落 2338.9–2375.1ms | 3 运行共享一个快窗；提示保留 |
| batch 进度请求数（n=3 场） | 3, 3, 3 | 13, 13, 14 | 进度按固定可见档位，无快窗放大 |
| external 外部启动→排队中（ms，n=3） | 1483.7, 1499.7, 1472.2；中位 1483.7，最慢 1499.7 | 1434.0, 1532.5, 1484.1；中位 1484.1，最慢 1532.5 | 外部启动能力保持 |
| external 短任务结束→完成行/摘要（ms，n=3） | 1947.4, 1900.1, 1923.6；中位 1923.6，最慢 1947.4；摘要 3/3 含 `1 / 1` | 1956.0, 1963.7, 1976.0；中位 1963.7，最慢 1976.0；摘要 3/3 含 `1 / 1` | 短任务直接结束能力保持 |
| large 300 节点进度更新（ms，n=3） | 4352.3, 4391.3, 4343.2；中位 4352.3，最慢 4391.3 | 397.5, 399.8, 389.1；中位 397.5，最慢 399.8 | 树请求 1 次/127,993B；进度仅活跃 ID |

### 未验证范围与回退

- 未验证真实网络延迟、真实站点长任务、多标签页或真实操作系统切后台/定时器节流；浏览器可见性为 CDP 主世界 `visibilityState` 模拟，离线重连由单测 `onlineManager` 覆盖。未测 1000+ 节点或并发写压测；大树样本为 300 节点单活跃运行。当时已跑前端全量 855 项，未跑后端测试（本项未改后端）；8765 真入口仅做只读页面/网络/健康走查，未在真实账本上发起暂停、继续或取消操作。
- 若出现积压、写等待、采集变慢或界面延迟回退，恢复 B 的刷新周期与简化回执校准即可：回退 `workbenchPolling.ts`、`WorkbenchPage.tsx`、`useWorkbenchState.ts`、`useWorkbenchProgress.ts`、`useWorkbenchControl.ts`、`workbenchLive.ts`、`WorkbenchTaskDetailPage.tsx` 的 C 改动，保留 A/B 提交与全部证据；无数据库、后端或规则迁移，回退到 B 提交 `4979783` 即可保留共享进度与操作回执。
