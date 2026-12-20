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
