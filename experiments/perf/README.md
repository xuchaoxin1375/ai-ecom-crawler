## 生产性能 P0 采集执行与写入基线测量

本目录保存[生产性能改进计划](../../docs/136-生产性能改进计划.md) P0 第一轮的可重放测量入口。脚本不开新采集路径、不修改生产代码：它以 `app/tests/test_execution.py` 的 `fixture_server`、`RULE_TEMPLATE` 与 `run_and_export` 为起点，在独立临时账本上放大商品数，通过轻量包装记录里程碑、阶段区间、数据库调用与文件写入。

原始运行产物与汇总只写入仓库外证据库，路径约定为 `/path/to/ai-ecom-crawler-evidence/experiments/perf/p0-baseline-20261220/`。本次结果的摘要、数据表与取舍见 [SPEC-158](../../docs/specs/SPEC-158.md)。

### 复跑入口

从仓库根目录运行，准备 Python 3.13 与应用开发依赖后执行：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync `
  python experiments/perf/p0_baseline.py `
  --evidence-dir /path/to/ai-ecom-crawler-evidence/experiments/perf/p0-baseline-20261220 `
  --run-label baseline-r3 `
  --rounds 3
```

`--evidence-dir` 必须在仓库之外，否则脚本拒绝运行。脚本把每轮指标与关键产物写入 `<evidence-dir>/runs/<run-label>/<scenario>/round-<n>/`，并把三轮汇总与逐轮值写入 `<evidence-dir>/runs/<run-label>/summary.json`。`--evidence-dir` 下没有自动清理旧运行；复跑时换 `--run-label` 或显式覆盖同名目录。

### 场景与固定输入

| 场景 | 入口 | 商品数 | 任务数 | 轮数 |
| --- | --- | --- | --- | --- |
| `cli10` | 独立 CLI `run_and_export` | 10 | 1 | 3 |
| `cli100` | 独立 CLI `run_and_export` | 100 | 1 | 3 |
| `web10` | Web 托管 worker，经 `/api/tasks` 与 `/api/tasks/{id}/start` | 10 | 1 | 3 |
| `web100` | Web 托管 worker，经 `/api/tasks` 与 `/api/tasks/{id}/start` | 100 | 1 | 3 |
| `web2x10` | Web 托管 worker，2 槽位并行两个任务 | 10 | 2 | 3 |
| `pause10` | 独立 Worker 在首件提交后暂停、恢复并导出 | 10 | 1 | 3 |
| `pause100` | 同 `pause10`，用于核对 `_write_progress` 的规模开销 | 100 | 1 | 1 |

固定条件：

- 规则来自 `RULE_TEMPLATE`，只替换本地商品站地址；规则版本为 `fixture-local@2026.11.21-1`，模板 SHA-256 写入汇总的 `meta.rule_template_sha256`。
- 页面内容由 `fixture_server` 生成唯一商品，根路径列出全部商品；`scope` 的 10 件上限由任务参数按场景覆盖，100 件场景的 `max_products=100`、`max_urls=100`。
- `max_seconds=30`、`max_attempts=1`、模板并发为 1；每次运行使用独立临时账本。`per_domain_rps` 参数请求 50，`DomainLimiter` 按 `RATE_LIMIT_MAX_RPS=10` 夹到实际 10 rps（100 ms 间隔），汇总中同时记录请求值和有效值。
- 每次运行核对：状态 `FINISHED`、`outcome=COMPLETED`、`valid_products` 等于目标商品数、商品源 URL 去重、任务 CSV 与九列导出 CSV 行数、`records.jsonl` 行数、`validate_run` 无错误、夹具请求集合与次数。Web 额外核对任务详情计数、任务 CSV 与 `/api/tasks/{id}/export` ZIP 内的 `products.csv` 行数。
- 暂停场景在首件商品 `mark_item` 成功后由独立控制连接 `request_pause`，确认进入 `PAUSED` 且 `task-progress.json` 写入，再 `request_resume` 用新 Worker 完成并走 `convert_task_to_run_dir` 与 `export_run`。恢复时生产代码会再次探测一次 `robots.txt`，该场景允许 2 次 robots 探测并单独记录；商品页仍只请求一次。

### 指标口径

- **里程碑**：`enqueue_ms` 是 `request_start` 返回时刻；`claim_wait_ms` 为入队到 `claim_tasks` 领取；首件/最后一件提交取 `store.mark_item` 对商品状态返回 `DONE` 的时刻；`finished_ms` 取任务 `update_task(state=FINISHED)` 返回时刻；`export_ready_ms` 对 CLI 取 `export_run` 返回，对 Web 取首个 `/api/tasks/{id}/export` 返回 200 且校验 ZIP 完成的时刻。各里程碑均从 `enqueue_ms` 起算。
- **阶段区间**：`limiter_wait`、`fetch_get`、`process_item`、`finish_item`、`mark_item`、`extract_product`、`validate_product`、`build_record`、`discover_urls`、`finalize`、`counts`、`write_progress`、`db_connect`、`convert`、`export_run` 等用单调时钟记录开始与结束。`fetch_get` 包含嵌套的 `limiter_wait`，`finish_item` 包含嵌套的 `mark_item`，`process_item` 包含取页与提取；汇总同时给汇总时长与区间并集覆盖时长，不能把这些嵌套项相加当作墙钟。Web 并行场景另给最早入队到最晚导出的 `scenario_wall_ms` 与入队间隔。
- **请求与网络**：请求数、重试数、状态码、字节数与响应耗时来自任务目录的 `requests.ndjson`，并用夹具请求列表独立核对次数和路径。`network_ms` 是请求记录中响应耗时的合计，不含限速等待。
- **数据库调用**：`db_connections_total` 统计 `TaskStore._connect` 进入次数；`db_sql_total` 为 SQLite trace 回调捕获的语句加上每条连接在注册回调前执行的两条 `PRAGMA`（`journal_mode` 与 `busy_timeout`）；`db_total_ms` 是 `_connect` 上下文含开闭连接的耗时合计。`method_calls` 记录各阶段 `TaskStore` 公开方法调用次数；`assert_lease` 内部调用 `check_lease`，两者均计数，不能直接相加当作唯一数据库调用。
- **落盘**：`file_writes` 统计运行期原子写、JSONL 追加、请求记录写入、桥接文件与导出文件等逻辑写入调用；`bytes` 取运行结束后任务目录的实际文件大小；`time_ms` 为被包装写入函数耗时。SQLite 数据库与 WAL 文件另列在 `db_files`，不计入文件写入字节。
- **并行与暂停**：Web 两任务场景每任务独立记录自身里程碑与区间，汇总另给场景墙钟与累加量；暂停场景的 `_write_progress` 与 `_counts` 单独记录调用次数、耗时与 `task-progress.json` 字节。

### 本次结论摘要

详细数字与逐轮值见 [SPEC-158](../../docs/specs/SPEC-158.md)，原始数据在证据库 `experiments/perf/p0-baseline-20261220/runs/baseline-r3/`。

- 独立 CLI 的导出可用中位数由 10 件的约 1.44 秒增长到 100 件的约 11.67 秒；Web 托管单任务由约 1.71 秒增长到约 11.02 秒。100 件 CLI 的限速等待中位数约 5.23 秒，占墙钟约 45%，限速加请求响应的等待约一半；100 件产品阶段从首件到最后一件约 9.90 秒，99 个间隔约 100.0 ms，基本贴合 10 rps 的 100 ms 间隔下限。
- 每件商品的数据库连接与语句数没有随规模上升：CLI 由 10 件的 12.3 连接/51.4 语句降到 100 件的 9.6 连接/41.1 语句，Web 单任务由 12.0/50.5 降到 9.5/40.7；差异来自固定的启动与收尾调用，每件增量约 9.3 个连接、40 条语句。文件写入同样由 10 件的约 5.8 次/5.4 KB 降到 100 件的约 4.2 次/4.5 KB。连接内部重复的 2 条 PRAGMA 占 100 件 SQL 语句数的约 47%。
- Web 两任务并行（2×10 件）场景墙钟中位数约 2.84 秒，两个任务基本同时收尾；共享 10 rps 后每次取页等待可能超过 0.1 秒轮询，`_loop` 顶部会重复做租约、任务状态与计数检查，使每任务每件平均连接由单任务的 12.0 升到 15.3、语句由 50.5 升到 60.4，额外开销仍主要落在限速等待区间内。
- 正常路径没有重复商品页或列表请求，重试为 0；暂停恢复会额外探测一次 `robots.txt`（10 件 13 次请求、100 件 103 次请求），商品与列表没有重复。Web 托管 worker 的入队到领取约 0.47 秒，主要来自轮询间隔；暂停时的 `_write_progress` 约 7 毫秒、进度文件约 457–461 B。
- 首轮取舍：不再为当前 10 rps、单任务路径单独优化逐件账本写入；若后续提高限速、提高并发或首件提交延迟成为目标，再对比“发现页批量去重读取”等不改事务边界的候选，并按本轮复测入口验证。Web 并行等待时的重复轮询检查与暂停恢复时的重复 `robots.txt` 探测登记为后续小候选。

### 边界

- 结论来自本机回环合成站点与临时 SQLite 账本，只覆盖规则夹具的静态采集、导出与暂停恢复；不代表真实站点、模型构建、浏览器采集或其他平台性能。
- 轻量包装与 SQLite trace 回调会给被观测路径增加开销；各场景与前后对照使用同一套包装，绝对毫秒值应按此理解，不能当作无插桩生产基准。
- 脚本依赖 `app/tests/test_execution.py` 的夹具与规则模板；测试夹具、规则或生产路径变化后，旧证据失效，需要重新运行并保留新的 `summary.json`。
- 运行期间日志级别继承测试夹具环境，`requests.ndjson` 与日志输出也计入被观测路径的 I/O 成本；真实部署的日志落盘策略不同。

## 工作台采集进度与刷新测量（P1，SPEC-159A/B/C）

本目录保存 P1 工作台反馈、共享进度和分层刷新的隔离测量入口。三者只操作临时 SQLite 账本、回环商品夹具和临时端口，证据目录必须在仓库之外（脚本拒绝仓库内路径），结束后回收服务、浏览器和临时目录。结论与取舍见 [SPEC-159A](../../docs/specs/SPEC-159A.md)、[SPEC-159B](../../docs/specs/SPEC-159B.md)、[SPEC-159C](../../docs/specs/SPEC-159C.md)。

### 入口与场景

- `p1_control.py`（SPEC-159A）：操作回执与读回链路；`--scenario normal/resume-queued/readback-fail/bulk-running/bulk-selected/all`（`all` 为默认），记录点击、回执、行/摘要/提示以及 GET 503/409 等路径。
- `p1_progress.py`（SPEC-159B）：共享进度同步；默认运行 `progress-sync` 与 `switch-terminal`，`--append-candidate` 补记独立刷新会话，记录树、最近行、摘要、进度请求 ID 集合与独立账本读数。
- `p1_workbench.py`（SPEC-159C）：刷新节奏与请求成本；固定六个场景：

| 场景 | 输入与动作 | 记录 |
| --- | --- | --- |
| `phase` | 托管 Worker、240 商品上限的单任务；3 轮点击暂停→已暂停、继续→运行中 | `click_to_pausing_dom_ms`、`click_to_paused_dom_ms`、`receipt_to_pausing_dom_ms`、`click_to_queued_dom_ms`、`click_to_running_dom_ms`、`poller_*_to_dom_ms`、POST 往返、整场请求计数 |
| `progress` | 选中运行与另一可见运行各完成一件商品，3 轮 | 树的进度轨迹、最近行和摘要首见新的 `x / y` 的毫秒数（选中/其他分开） |
| `cost` | 活跃页（选中 + 另一可见运行）、空闲页、隐藏 2.5s 与恢复 | 6s 活跃/空闲窗口与 2.5s 隐藏窗口内按 `state/progress/tree/recent/task_detail/other_api` 分类的请求数与解码字节；恢复首个 API 毫秒与立即触发的请求数（首个 API 返回时响应字节未必已到齐） |
| `batch` | 3 个运行批量暂停且账本保持 PAUSING | 点击后 7s 状态请求偏移与间隔、进度请求 ID 分组、最终行与持久提示 |
| `external` | 页外启动运行后立即写入完成项并结束 | 外部启动到行出现排队中的毫秒、完成到行/摘要 `1 / 1` 的毫秒 |
| `large` | 300 个节点 + 单个活跃运行完成一件商品 | 初始/加载后树请求数与字节、进度请求 ID 集合、进度到树文本的毫秒 |

复跑（从仓库根目录，先构建前端）：

```powershell
cd app/frontend; npm run build; cd ../..
python -m uv run --project app --extra dev --frozen --no-sync `
  python experiments/perf/p1_workbench.py `
  --evidence-dir /path/to/ai-ecom-crawler-evidence/experiments/perf/p1-workbench-20261220 `
  --run-label candidate-r1 --rounds 3 --window-ms 6000
```

基线与候选对照时，在独立检出（例如临时 `git worktree`，SPEC-159C 基线为提交 `4979783`）安装依赖并构建 `app/frontend`，再用 `--frontend-dist <基线检出>/app/frontend/dist` 指向基线构建；不要修改或提交主仓库的 `dist/`，也不要用会让清理工作树连带删除主仓库 `node_modules` 的链接方式。汇总里的 `meta.dist_index_sha256` 固定该次运行的前端构建。

### 口径与边界

- **时钟校准**：浏览器事件与 DOM 用 `performance.timeOrigin + performance.now()` 的 epoch 毫秒，Python 请求日志用 `time.time()` 毫秒。跨时钟相减前先做 7 次最小往返探针，记录 `clock.offset_ms` 与 `clock.probe_rtt_ms`（本轮通常小于 3 ms），结果按校准后的时钟换算；同一时钟内的差值（点击到 DOM、POST 往返、固定请求窗口）直接计算。
- **DOM 采样**：`SNAPSHOT_SCRIPT` 在 `requestAnimationFrame` 中读取行、树节点、摘要和提示文本；时间戳是 DOM 变化后下一动画帧读取到的时刻，不等同绘制完成（paint）时间。
- **页面可见性**：Patchright 的 `page.evaluate` 在隔离世界执行，直接覆写 `document.visibilityState` 不会影响应用主世界的 focusManager；隐藏/恢复使用 CDP `Runtime.evaluate` 在主世界覆写 `visibilityState` 并派发冒泡的 `visibilitychange`。这覆盖 React Query 的聚焦检查，但不等同真实切标签页或浏览器的后台定时器节流；断网/恢复由 `useWorkbenchProgress.test.tsx` 的 `onlineManager` 用例覆盖，浏览器脚本未模拟断网。
- **服务端观察**：`poller_paused_to_dom_ms`／`poller_running_to_dom_ms` 的参考时刻来自独立 `StatePoller` 每 15 ms 一次 HTTP GET 的观察，不是账本事务提交时刻；DOM 若经回执或补读更快到达，该差值可为负。它只用于辅助说明，不作为服务端状态机时延。
- **场景隔离**：phase 使用 240 商品上限，避免基线较慢的状态节奏下任务提前自然结束；每场景使用独立临时账本、端口和浏览器上下文。`phase.json` 的请求计数含页面加载和 3 轮暂停/恢复（清理取消请求不计入）；`cost.json` 的活跃/空闲窗口为 6s（`--window-ms 6000`），隐藏窗口为 2.5s 且之前留 0.35s 稳定期，恢复窗口为恢复后 1.5s；`batch.json` 观察点击后 7s；`large.json` 为 300 节点树。
- **证据与复跑**：SPEC-159C 正式对照使用 `p1-workbench-20261220/runs/{baseline,candidate}-r{1,2,3}/`，每份 `summary.json` 的 `meta` 记录前端 dist 哈希、轮数和窗口；脚本不会自动清理同名目录，重试或 smoke 目录不要混入正式结论。复跑换 `--run-label`。

## 工作台托管长任务、成本与槽位交接测量（P1，SPEC-161）

`p1_longtask.py` 承接[SPEC-160](../../docs/specs/SPEC-160.md) 的性能待补证和 [137 的下一轮](../../docs/137-工作台采集进度与操作反馈改进计划.md#当前结论与下一轮)。脚本只操作仓库外的临时 SQLite 账本、回环夹具、临时端口、真实托管 Worker 和临时 Chromium，不修改生产代码、不向日常 8765 账本写测试数据；结束时关闭浏览器、服务、Worker 线程与临时目录。结论与表格见 [SPEC-161](../../docs/specs/SPEC-161.md#验证记录)。

### 入口

从仓库根目录先构建当前前端，再运行（证据目录必须在仓库外）：

```powershell
cd app/frontend; npm run build; cd ../..
python -m uv run --project app --extra dev --frozen --no-sync `
  python experiments/perf/p1_longtask.py `
  --evidence-dir /path/to/ai-ecom-crawler-evidence/experiments/perf/p1-longtask-20261220 `
  --run-label final-r3 --scenario longtask --scenario slot `
  --products 2000 --rounds 4 --pairs 5 --trials 5
```

`--scenario` 可重复；`slot` 不需要前端构建。脚本在仓库或证据目录校验失败、状态等待超时、空状态或意外终态时立即失败，保留此前块级 `progress.json` 并在同目录写 `<scenario>-error.json`。

### 场景与固定输入

- **`longtask`**：一个隔离账本内创建三个任务定义。`n-selected` 与 `n-other` 各以 `max_products=2000`、`max_seconds=600` 启动，共享 10 rps 域限速；`n-complete` 在最后以 10 件做自然完成与导出核对。托管 Worker `max_tasks=2`、`per_domain_rps=10`。四轮按 `closed→foreground→background`、`background→foreground→closed`、`foreground→background→closed`、`closed→background→foreground` 交错执行，每块 5 对暂停/恢复，每状态各 20 次暂停与 20 次恢复。
- **`slot`**：独立临时账本、单槽位 `Worker(max_tasks=1, max_browser_tasks=0)`，同一夹具下顺序提交 `slot-a`、`slot-b` 各 3 件；先等待 Worker 进入空闲休眠，再入队 A，A 首件提交后入队 B，分别记录完成提交、线程退出、join 回收、下一次 `claim_tasks` 调用/返回、任务首次执行与首件提交。

### 指标口径

- **页面状态**：`closed` 无工作台页面，仅通过 API 控制；`foreground` 工作台页面可见并点击行内暂停/继续；`background` 页面经 CDP 主世界覆写 `visibilityState` 模拟隐藏，API 控制后在每次恢复时观察；页面首次打开单独记录，不计入块窗口。
- **时延分段**：浏览器时间戳为 `performance.timeOrigin + performance.now()`；服务端为 Python epoch 毫秒；每次打开页面先做 7 次最小往返校准，汇总记录 `offset_ms` 与 `probe_rtt_ms`（本轮约 0.2–0.3／1.1–1.2 ms）。点击取 DOM 点击捕获；请求发送/接收优先以浏览器 `PerformanceResourceTiming` 校正 Playwright 事件延迟，无法匹配时才用 Playwright 事件时间；服务端阶段提交来自 `TaskStore` 过渡、`update_task`、`claim_tasks` 包装；首次读到指携带目标状态或计数的首个 API 响应结束时刻；DOM 变化取 `MutationObserver` 调度后 `requestAnimationFrame` 中读取的快照；下一绘制机会取快照后的 `setTimeout(0)` 任务时刻，不等同像素级 paint。
- **进度可见**：服务端 `mark_item` 成功提交 `DONE` 商品记录为接纳；DOM/响应按“同一任务、分母等于商品候选数且已处理数 ≥ 该商品序号”判定首次覆盖，兼容多件合并刷新，不要求逐个中间值出现。`selected` 要求树、最近行与运行摘要三处都覆盖；`other` 要求树与最近行。块尾在进度截止时刻后等待目标序号覆盖再截断，避免把观察窗口截断误计为漏显。
- **成本与吞吐**：进程 CPU 用 `psutil` 取本进程（服务、Worker、夹具与观测脚本）和后代进程（Playwright/Chromium）的 user+system 差值除以块墙钟；SQLite 在连接工厂中记录 `BEGIN IMMEDIATE`、普通写语句与 `commit` 的调用耗时及 busy/locked 错误数，`BEGIN IMMEDIATE` 时长含获取写锁等待；请求数/字节同时列服务端 ASGI 响应字节（状态行＋头＋体）、浏览器解码后的 API 体字节与 CDP `encodedDataLength`（含头与压缩后的传输量）；吞吐为块内两任务 `DONE` 商品提交数除以块窗口；目标站点请求来自夹具实际收到路径。
- **正确性**：每次暂停结清后核对账本计数恒等式与 `task-progress.json` 是否匹配；取消后要求状态 `CANCELLED`、无新提交、计数稳定、失败项仅为 `task_cancelled`；独立 GET 计数、商品源 URL 集合、`products.jsonl`、`products.csv` 行与集合、导出 ZIP 内容一致，任务 `requests.ndjson` 无重复商品路径；`n-complete` 完成状态 `FINISHED` 且 10 件导出齐。

### 证据与边界

- 正式证据在仓库外 `experiments/perf/p1-longtask-20261220/runs/final-r3/`：`longtask.json`（汇总、块、样本与核对）、`longtask-sessions.json`、`longtask-browser-requests.json`、`longtask-cdp.json`、`longtask-commits.json`、`slot.json`；`runs/` 下其他 smoke、final-r1、final-r2 目录不参与正式结论。[SPEC-162](../../docs/specs/SPEC-162.md#验证记录) 的槽位交接对照使用 `final-r3/slot.json`（修复前）与 `spec162-slot-r1/slot.json`（修复后）。
- 仅覆盖本机 Windows 回环合成站点、静态夹具规则、10 rps、单机单进程 Worker、无头 Chromium 与模拟页面可见性；不代表真实站点、真实网络、浏览器后台定时器节流、多标签页、多机部署、真实模型或 Linux/WSL2。DOM 与“下一绘制机会”仍是观测值，未做像素级 paint 追踪；页面 CPU 包含 Playwright 驱动进程，服务端 CPU 与观测脚本、夹具线程同进程，绝对值应按口径理解。首次打开加载静态资源约 385 KB，后续打开命中浏览器缓存（CDP 传输约 12–21 KB），不能把后续较小传输当作零加载成本。
- 观测器（DOM 快照、响应体读取用于识别首次读到、`psutil` 与 SQLite 包装）会给被测路径增加开销，各页面状态使用同一套观测框架；`304` 响应仍有服务端生成与序列化成本，本轮只按响应头/体字节计量，未拆出独立成本。

## 无人操作的工作台进度与 CPU

`p1_steady.py` 复用 `p1_longtask.py` 的临时服务、时间校准和导出核对。需先在 `app/frontend` 构建前端，并使用已安装 Chromium 和 psutil 的应用开发环境。从仓库根执行，输出到私有证据库的新文件。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p1_steady.py --output ../ai-ecom-crawler-evidence/experiments/perf/p1-steady-20261220/recheck.json
```

三轮交错比较页面关闭、普通前台和带 DOM 观测的前台。默认窗口 15 秒，`--seconds` 可选 10 至 30。每轮仅在准备时选择任务，期间不执行控制操作。仅观测组测可见延迟，收尾额外 4 秒不计入 CPU。漏显、样本不足、目标超限、导出失配或窗口异常时检查退出码与证据。逐次值与测量边界见 [SPEC-163](../../docs/specs/SPEC-163.md#验证记录)。

## 浏览器列表固定等待对照

`p2_listing.py` 仅用本地 Chromium 合成站点。先按应用说明准备 Chromium 和开发环境，再从仓库根执行。使用仓库外的新文件，避免覆盖已保存的对照。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p2_listing.py --output ../ai-ecom-crawler-evidence/experiments/perf/p2-listing-20261220/recheck.ndjson
```

同步点击、窗口与容器滚动分别三轮，另测延迟、重复、无新增和分批追加。每次独立启动浏览器，结果逐行落盘。先检查 `correct` 和 `cleanup` 再比较耗时。实验已知会输出 `Reject shortcut: ['split']`，表示首个新增节点不足以证明该批已加载完毕。禁止根据成功样本直接修改生产默认值。测量边界和结果见 [SPEC-164](../../docs/specs/SPEC-164.md#验证记录)。

## 可判定完成页面对照（SPEC-165）

`p2_completion.py` 对照同步点击/窗口滚动/容器滚动，以及异步页面的朴素完成标志和动作关联快照策略；夹具在脚本内提供旧标志未清、先隐藏按钮后追加、重复节点、分批间隔变化、请求失败和无完成标志场景。输出到仓库外新文件，逐行 NDJSON，不修改生产代码。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p2_completion.py --output /path/to/ai-ecom-crawler-evidence/experiments/perf/p2-completion-20261221/final-r2.ndjson
```

同步点击使用 `settle_ms: 0` 三轮均正确，总耗时中位 5473.9→2270.9 ms；窗口与容器滚动设 0 各 0/3 正确，只采到 2/6 件却仍 `COMPLETED`。异步页面普通场景朴素标志与关联快照都能节省约 1 秒，但旧标志未清时朴素标志 0/2 只采到 2/4 件，关联快照通过全部反例并在无标志时保持原等待。先检查 `correct` 和 `cleanup`；结论见 [SPEC-165](../../docs/specs/SPEC-165.md#验证记录)。

## 浏览器启动与退出成本拆分（SPEC-166）

`p2_lifecycle.py` 在真实 `BrowserFetcher` 外包一层计时代理，拆分启动/退出内部阶段，并隔离测试 `stderr_ready`、`fast_shutdown`、`combined` 三个进程内候选；不修改生产代码。默认每种策略 5 轮，结果逐行落盘。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p2_lifecycle.py --trials 5 --output /path/to/ai-ecom-crawler-evidence/experiments/perf/p2-lifecycle-20261221/candidates-r2.ndjson
```

基线单任务启动中位 808.4 ms（`wait_devtools` 515.6、`playwright_start` 234.8、`connect_cdp` 26.5），退出中位 208.5 ms（`browser.close` 双峰约 5/109 ms、`taskkill` 约 116.9、清理约 60）。`stderr_ready` 启动降到约 568.7 ms；`fast_shutdown` 退出降到约 162.6 ms 但放弃优雅关闭；所有候选均核对商品与清理。阶段、范围和判定见 [SPEC-166](../../docs/specs/SPEC-166.md#验证记录)。

## 异步浏览器 actor 复用与隔离回收（SPEC-167）

`8511460` 的 `p2_reuse.py` 对比逐任务新建浏览器与「专用 asyncio 线程持有唯一 `async_playwright`/浏览器 + 每任务独立 context」的异步 actor 池；三个任务共用隔离夹具（任务 A 写 cookie/localStorage/sessionStorage 并加载缓存脚本，B/C 探测），记录任务/试次墙钟、池启停、context 创建/关闭、首件、请求与回收。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p2_reuse.py --trials 3 --output /path/to/ai-ecom-crawler-evidence/experiments/perf/p2-reuse-20261221/async-final-r1.ndjson
```

三轮交错：三任务总耗时中位 7470.7→3907.4 ms，含池启停的试次总耗时 7516.7→4359.3 ms，各轮三任务首件均值的中位数为 1515.9→573.8 ms（未计池启动）。两组启动方式与浏览器程序也有差异。缓存命中和泄漏页面实际关闭由下一轮补证。实验只验证本地顺序任务，生产化需另立规格设计 worker/pool 级资源登记、崩溃回收、配置键与并发语义；证据见 [SPEC-167](../../docs/specs/SPEC-167.md#验证记录)。

## 区分启动方式与跨任务复用（SPEC-168）

当前 `p2_reuse.py` 默认轮换五组。`baseline` 走生产入口，`async_fresh` 和 `async_actor` 使用 Patchright 默认无头程序，`full_fresh` 和 `full_actor` 显式指定生产 Chromium。每对仅改变浏览器和驱动的生命周期，`fresh` 每任务重新创建，`actor` 在三任务之间保留，每个任务都新建 context。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p2_reuse.py --trials 5 --output /path/to/ai-ecom-crawler-evidence/experiments/perf/p2-attribution-20261221/rotation-r1.ndjson
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p2_reuse.py --probe --strategies full_actor,async_actor --trials 1 --output /path/to/ai-ecom-crawler-evidence/experiments/perf/p2-attribution-20261221/probe-r1.ndjson
```

选择仓库外的新文件。按 `strategy` 汇总 `trial_total_ms` 和 `trial_first_commit_ms` 的中位数，二者包含首次启动。`tasks_total_wall_ms` 只累加三次 `run_and_export`，会漏掉实验侧启停。检查 `binaries` 的实际路径与版本。`--probe` 另跑缓存和泄漏回收，不生成整轮耗时。边界和结论见 [SPEC-168](../../docs/specs/SPEC-168.md#验证记录)。

## 单次 Chromium 启动就绪探测（SPEC-170）

同一 `p2_lifecycle.py` 追加 `short_connect`。它保留生产任务路径、Chrome 程序和版本字段，单独替换本机 DevTools 的 HTTP 探测。连接和读响应分别计预算。基线和候选均记录每次 TCP 连接、DevTools 等待、CDP 握手、首件入账及整个任务的耗时。另跑两个故障用例核对延迟响应和启动失败后的清理。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p2_lifecycle.py --strategies baseline,short_connect --trials 7 --output /path/to/ai-ecom-crawler-evidence/experiments/perf/p2-startup-20261221/paired-r1.ndjson
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p2_lifecycle.py --probe-checks --output /path/to/ai-ecom-crawler-evidence/experiments/perf/p2-startup-20261221/faults-r1.ndjson
```

每次选仓库外的新文件。按策略统计中位数，并按 `trial` 配对比较。两个指标的计时起点不同，`launch_total` 从浏览器初始化开始，`first_commit_ms` 从采集任务执行开始。检查 6 件商品的完整 URL 集合与 `cleanup`。结果与决策见 [SPEC-170](../../docs/specs/SPEC-170.md#验证记录)。

## 首件入账的分段计时（SPEC-171）

`--first-item` 使用与短连接实验相同的夹具。原始记录 `first_item_trace` 按调用开始顺序列出区间，`parent` 为父区间在数组中的下标，空值表示顶层。`first_item_ms` 已扣除包含的子区间。该表与 `first_commit_ms` 从同一入口计时。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p2_lifecycle.py --first-item --strategies baseline,short_connect --trials 8 --output /path/to/ai-ecom-crawler-evidence/experiments/perf/p2-first-item-20261221/paired-r1.ndjson
```

按 `trial` 配对。`robots` 总时长读取原始区间，净时长读取 `first_item_ms`。`enqueue_item` 包含初始种子写入，单独统计列表商品入队时只取父区间为 `listing_discovery` 的行。结果见 [SPEC-171](../../docs/specs/SPEC-171.md#验证记录)。
