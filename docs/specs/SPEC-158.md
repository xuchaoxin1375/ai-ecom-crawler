---
title: P0 采集执行与写入基线测量
spec_id: SPEC-158
document_type: spec
status: implemented
owner: OpenCode
design: ../136-生产性能改进计划.md
updated: 2026-12-20
---

# SPEC-158 P0 采集执行与写入基线测量

承接 [SPEC-157](SPEC-157.md) 与[生产性能改进计划](../136-生产性能改进计划.md)的 P0 第一轮：测出从入队到导出的分段开销，再决定是否改代码。本规格不修改生产行为，只新增可重放的测量入口、仓库外证据和结论。

正确结果依据来自现有契约与夹具：[测试策略](../23-测试策略.md)、[状态与计数契约](../09-任务状态与计数契约.md)、`app/tests/test_execution.py` 的 `fixture_server`、`RULE_TEMPLATE` 与 `test_fixture_rule_runs_and_exports`。首轮用同一合成商品站比较 10 与 100 件唯一商品；固定页面内容、规则版本、并发、重试和预算，限速沿用夹具参数并记录运行时的实际有效值。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 可重放测量脚本 | OpenCode | IMPLEMENTED | `experiments/perf/p0_baseline.py`、`experiments/perf/README.md`、`experiments/README.md` |
| T2 证据、结论与交接 | OpenCode | IMPLEMENTED | `docs/specs/SPEC-158.md`、`docs/specs/README.md`、`docs/15-交接.md`、`docs/136-生产性能改进计划.md` |

原始账本、CSV、NDJSON、诊断文件和汇总只写仓库外证据库；仓库只保留脚本、说明、规格摘要和复核结论。本次复核路径为证据库 `experiments/perf/p0-baseline-20261220/runs/baseline-r3/`，入口是 `summary.json` 与各场景 `round-*` 下的 `metrics.json`。

## 验收

- 测量入口复用 `app/tests/test_execution.py` 的 `fixture_server` 与 `RULE_TEMPLATE`，在独立临时账本上运行；对每个场景核对实际发现数、唯一商品数、接纳数、去重、九列 CSV 行数、计数字段和停止理由，不能把上限截断、响应为空或提早停机计作正常结果。
- 分别记录独立 CLI 单任务、Web 托管 worker 单任务及两任务并行（槽位允许时）的里程碑：入队到领取、首件成功提交、最后一件提交、任务落盘和导出可用。另记请求数／重试数、限速等待与网络等待、每件数据库连接／语句调用、文件落盘次数与字节；最终导出与暂停时的 `_write_progress` 单独量。
- 并行场景保存各阶段时间区间并计算覆盖范围，不把嵌套阶段（如限速等待在取页内）相加当作墙钟；各场景至少交错测三轮，保留逐轮值、中位数与最慢轮。
- 按测量结果给出下一步取舍：区分等待主导与逐项读写开销，验证是否存在重复请求或可消除的冗余读取；未测项和未授权真实站点／模型费用明确留档。
- 运行 P0 定向用例、脚本自身校验和文档检查；新增或被修改的文档链接可按 `--require-tracked` 核验。

## 验证记录

2026-12-21 复核轮次数。历史证据只有一轮 `pause100`，尚缺两轮才能满足各场景至少三轮的验收要求。

2026-12-20 完成。源码快照 `b4eaace22e5dfb66536eedb84b8a4a4b6ed69faf`，Windows 11 `10.0.26200`，Python 3.13.13，SQLite 3.53.0，Intel Core i5-13400（16 逻辑线程）；脚本 SHA-256 与规则模板 SHA-256 记在 `summary.json` 的 `meta` 中。未进行真实站点、真实模型、浏览器采集或其他平台验证。

### 入口与命令

- 定向用例（改动前复核）：`python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py runtime -k test_fixture_rule_runs_and_exports -k test_full_archive_replays_offline -q`，2 项通过；`python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py runtime -k test_pause_settles_and_resume_requeues -k test_cancel_rejects_late_result -k test_worker_takes_over_expired_task -q`，3 项通过。
- 基线运行：`python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p0_baseline.py --evidence-dir /path/to/ai-ecom-crawler-evidence/experiments/perf/p0-baseline-20261220 --run-label baseline-r3 --rounds 3 --scenarios all`，退出码 0；7 个场景的全部轮次自检通过（`pause100` 仅 1 轮，其余 3 轮）。
- 脚本静态检查：`python -m uv run --project app --extra dev --frozen --no-sync ruff check experiments/perf/p0_baseline.py` 通过；`python -m py_compile experiments/perf/p0_baseline.py` 通过。
- 文档与导出门禁：`python scripts/check_docs_links.py --require-tracked` 通过（305 个文件、3197 条链接）；`python scripts/check_examples.py` 通过；`python scripts/export_docs.py` 与 `python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip` 通过（317 个文件）；`git diff --cached --check` 与行尾检查通过（改动文件均为 LF）。

### 固定条件与自检

规则来自 `RULE_TEMPLATE`（只替换本地商品站地址；`fixture-local@2026.11.21-1`）；`max_seconds=30`、`max_attempts=1`、并发 1；`per_domain_rps=50` 被 `DomainLimiter` 夹到实际 10 rps（100 ms 间隔）。每次运行核对状态 `FINISHED`、`outcome=COMPLETED`、有效商品数、九列 CSV、`records.jsonl`、`validate_run`、夹具请求集合与服务端请求日志；Web 另核对 `/api/tasks/{id}`、任务 CSV 与 `/api/tasks/{id}/export` ZIP 内的 `products.csv` 行数。全部场景通过，未用上限截断、空响应或提前停机结果替代正常完成。

### 里程碑与核对（中位数；括号内为最慢轮）

| 入口与输入 | 领取等待 ms | 首件提交 ms | 全部提交 ms | 导出可用 ms | 请求数／重试数 | 每件数据库调用（连接／SQL；SELECT／WRITE） | 有效商品数与输出核对 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 独立 CLI，10 件，单任务（3 轮） | 12.9 (13.8) | 362.2 (366.0) | 1275.0 (1291.2) | 1442.2 (1451.1) | 12／0 | 12.3／51.4；15.9／3.5 | 10 件唯一，任务 CSV／九列导出／records／`validate_run` 通过 |
| 独立 CLI，100 件，单任务（3 轮） | 13.3 (13.3) | 1471.1 (1556.4) | 11374.6 (11457.2) | 11670.3 (11675.8) | 102／0 | 9.6／41.1；12.7／3.1 | 100 件唯一，输出与计数全部通过 |
| Web 托管 worker，10 件，单任务（3 轮） | 470.1 (473.1) | 772.5 (773.6) | 1673.6 (1675.5) | 1709.7 (1714.7) | 12／0 | 12.0／50.5；15.6／3.5 | 10 件唯一，任务详情／CSV／导出 ZIP 通过 |
| Web 托管 worker，100 件，单任务（3 轮） | 469.6 (489.0) | 1056.2 (1059.6) | 10969.6 (10970.7) | 11016.3 (11016.9) | 102／0 | 9.5／40.7；12.5／3.1 | 100 件唯一，任务详情／CSV／导出 ZIP 通过 |
| Web 托管 worker，2 任务各 10 件并行（3 轮） | 任务最长 428.2 (429.7) | 任务最长 993.1 (999.6) | 任务最长 2793.2 (2817.1) | 场景墙钟 2843.8 (2859.7) | 24／0 | 单任务均值 15.3／60.4（含等待轮询重复检查） | 两任务各 10 件，合计 24 次请求、ZIP 各 10 行，通过 |
| 独立 Worker，10 件暂停后恢复并导出（3 轮） | 13.8 (13.9) | 379.9 (383.4) | 1629.7 (1660.8) | 1876.1 (1888.2) | 13／0（robots 2 次） | 13.7／56.8；17.5／3.7 | 暂停于首件后，进度文件 457 B，恢复输出与导出通过 |
| 独立 Worker，100 件暂停后恢复并导出（1 轮） | 13.9 | 1395.4 | 11673.3 | 11912.1 | 103／0（robots 2 次） | 9.7／41.5；12.8／3.1 | 暂停于首件后，进度文件 461 B，恢复输出与导出通过 |

表中请求数包含 1 次 `robots.txt` 探测、1 次列表页和全部商品页；暂停恢复场景因恢复时再次执行 `TaskRunner.run` 的 robots 探测而多 1 次 `robots.txt`（商品页与列表没有重复）。`导出可用` 对 CLI 取 `export_run` 返回，对 Web 取首个导出 ZIP 请求返回 200 并完成校验；Web 场景的全部提交与导出之间的落盘加 ZIP 约 36–47 ms。

### 分段耗时（100 件单任务中位数，嵌套阶段不可相加）

| 观测项 | 独立 CLI 100 件 | Web 托管 100 件 |
| --- | --- | --- |
| 入队到导出可用 | 11670.3 ms | 11016.3 ms |
| 任务收尾 `finished` | 11423.5 ms | 11005.4 ms |
| 列表与全部商品页拉取 `fetch_get`（含限速等待） | 6084.7 ms | 7669.3 ms |
| 限速等待 `limiter_wait`（嵌套在取页内） | 5234.7 ms | 6507.4 ms |
| 请求响应网络耗时合计（不含限速等待） | 699.4 ms | 1096.5 ms |
| 首件提交到最后一件提交（99 个间隔） | 9903.6 ms，约 100.0 ms／件 | 9913.5 ms，约 100.1 ms／件 |
| 数据库 `_connect` 合计 | 3189.8 ms，960 次连接，4105 条 SQL | 1574.7 ms，948 次连接，4069 条 SQL |
| 数据库语句构成（100 件总） | SELECT 1266／WRITE 305／TXN 614／PRAGMA 1920 | SELECT 1254／WRITE 305／TXN 614／PRAGMA 1896 |
| `mark_item`（含导航项 1 次） | 1125.6 ms | 379.2 ms |
| `finish_item`（含提交与 JSONL） | 2374.7 ms | 1540.9 ms |
| `process_item`（含取页与提取） | 7474.3 ms | 8220.1 ms |
| 页面处理（提取／校验／记录） | 120.6／1.6／1.2 ms | 117.7／1.5／1.2 ms |
| 文件写入（次数／字节／写入耗时） | 418／450 386 B／816.0 ms | 411／245 908 B／838.8 ms |
| 任务落盘 `finalize` / 计数 `_counts` | 33.8／3.0 ms | 26.6／2.4 ms |
| 导出桥接 `convert` / `export_run` | 2.5／30.3 ms | 不适用；首个 ZIP HTTP 返回需另行计入 |
| 每件平均（按有效商品数） | 9.60 连接、41.05 SQL、4.5 KB 文件 | 9.48 连接、40.69 SQL、2.5 KB 文件 |

其他规模事实：

- 10 件到 100 件，CLI 每件平均连接 12.3 → 9.6、SQL 51.4 → 41.1，Web 12.0 → 9.5、SQL 50.5 → 40.7；每件平均没有随规模上升，下降到固定启动／收尾开销被摊薄。100 件相对 10 件的增量约为每件 9.3 个连接、40 条 SQL。
- 100 件 CLI 的限速等待约占总墙钟 44.9%，加上请求响应约 50.8%；从首件提交到最后一件提交约为 10 rps 下限（100 ms／件）。每件账本与落盘开销大多落在限速等待区间内，当前单任务墙钟还包含约 1.3 秒高于该下限的发现与处理开销。
- 每条连接重复执行 2 条 PRAGMA（`journal_mode` 与 `busy_timeout`）；100 件场景占 SQL 语句数约 47%。Web 服务保留空闲 WAL 连接后，100 件数据库耗时由 CLI 的 3.19 秒降到 1.57 秒，`mark_item` 由 1.13 秒降到 0.38 秒。
- Web 两任务并行共享 10 rps 时，取页等待超过 0.1 秒轮询会触发 `_loop` 顶部重复检查；每任务连接由单任务 10 件的 120 次增到 153 次，额外约 33 次连接来自约 11 次轮询迭代、每次 3 条连接检查（每件约 3.3 次），仍被等待区间吸收。
- 暂停场景 `_write_progress` 中位数 7.30 ms（10 件）与 7.57 ms（100 件）；进度文件 457 B 与 461 B。正常路径不调用 `_write_progress`。

### 取舍与交接

- **采用**：本轮基线作为 P0 后续对照的固定入口，证据保留在仓库外 `experiments/perf/p0-baseline-20261220/runs/baseline-r3/`；脚本与口径写入 `experiments/perf/README.md`。
- **放弃或暂缓**：不为当前 10 rps 单任务路径单独优化逐件 `mark_item`、JSONL 追加或文件 fsync；它们已被限速间隔覆盖，单独优化在 100 件测试中难以稳定降低墙钟，且大改事务边界需要重新设计持久性保护。暂不实施发现页批量去重、连接复用等生产改动。
- **保留的候选与复审条件**：若后续提高域名限速、提高任务并发、或首件提交延迟成为目标，再验证发现阶段每个链接重复查询 `_remaining_product_limit`、并行轮询重复读与连接内 2 条 PRAGMA；暂停恢复重复 robots 探测只在小任务或高频恢复时可能值得合并，当前仅登记。Web 托管 worker 的领取等待约 0.47 秒来自 0.5 秒轮询间隔，转入 P1 工作台响应与轮询观察。
- **未测与风险**：未测真实站点、模型费用、浏览器采集、Linux／WSL2、跨设备与高并发；本机结果受插桩开销与测试日志环境影响的绝对毫秒值不能直接当作生产吞吐；原始数据与派生核对只在仓库外证据库，未提交进版本控制。
- **验证结论**：必需验收项全部有实际运行证据，`implemented` 等待项目方验收；本轮不改生产代码，无需回滚生产行为。主代理完成复核，未做独立复核。
