---
title: Worker 完成线程先回收再领取
spec_id: SPEC-162
document_type: spec
status: verified
owner: OpenCode
design: ../137-工作台采集进度与操作反馈改进计划.md
updated: 2026-12-20
---

# SPEC-162 Worker 完成线程先回收再领取

承接 [SPEC-161](SPEC-161.md) 的单槽位交接分段：完成提交到 join 回收中位 489.2 毫秒，回收后到下次 `claim_tasks` 调用开始 500.5 毫秒，合计完成到领取中位 1002.8 毫秒。原因是 `runtime/worker.py` 的 `_run_loop` 先按 `running` 字典长度计算容量并领取，后回收已结束线程，且回收后仍睡一个完整 `poll_interval`。项目方已验收 [SPEC-161](SPEC-161.md)，并批准另立本生产规格。只调整循环内回收与领取顺序，不引入提交通知、不改变轮询周期、数据库契约、限速、状态机或并发上限。

## 任务与边界

`W/` 为 `app/src/ecom_crawler/runtime/worker.py`，`T/` 为 `app/tests/test_control_flow.py`。

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 回收顺序修正 | OpenCode | IMPLEMENTED | W |
| T2 确定性回归与交接复测 | OpenCode | IMPLEMENTED | T、`experiments/perf/p1_longtask.py`（仅复跑验证，如需）及其证据、本页 |
| T3 文档与索引 | OpenCode | IMPLEMENTED | `docs/specs/SPEC-161.md`、`docs/specs/SPEC-162.md`、`docs/specs/README.md`、`docs/15-交接.md`、`docs/136-生产性能改进计划.md`、`docs/137-工作台采集进度与操作反馈改进计划.md` |

## 验收

- **R-1 回收先于容量与领取。** `_run_loop` 每轮先检查并 join 已结束任务线程、将其移出 `running`，再计算 `capacity` 并调用 `claim_tasks`；`stop_event`、`exit_when_idle`、暂停/取消、租约过期接管、资源清理与 `max_tasks` 上限语义保持不变。
- **R-2 确定性回归。** 用可控 sleep 步进单槽位 Worker：两个任务排队，任务 A 结束且线程退出后，释放一次轮询唤醒必须完成回收并领取任务 B（修复前 B 仍为 `QUEUED`），并发不超过 1，B 最终完成并写出结果；同时现有暂停、取消、租约与并发测试通过。测试不依赖真实等待完整轮询周期。
- **R-3 交接复测。** 复用 `experiments/perf/p1_longtask.py --scenario slot` 在修复前后同机各测至少 5 轮，记录完成→回收、回收→领取开始、完成→领取与首次提交；预期完成→回收仍约 0.5 秒，回收→领取开始接近 0，完成→领取从约 1.0 秒降到约 0.5 秒，首件处理不进交接分段。
- **R-4 检查与回退。** `ruff check`、定向回归、文档链接与导出检查通过；无数据迁移。回退撤销本次循环顺序改动与测试即可，保留 SPEC-161 证据与基线；不调整生产限速或接口契约。

## 验证与回退

复用 `tests/test_control_flow.py` 的 `StaticFetcher` 与临时账本夹具；交接复跑使用仓库外证据目录 `experiments/perf/p1-longtask-20261220/runs/`，以 `final-r3` 为修复前基线，新建修复后运行标签，不覆盖旧证据。验证命令从仓库根目录执行，按 [测试策略](../23-测试策略.md) 选受影响分组与定向用例。

## 验证记录

2026-12-20，Windows、Python 3.13.13、基线 `edc4571`。改动只在 `app/src/ecom_crawler/runtime/worker.py` 的 `_run_loop`：把已结束线程的检查、`join` 与移出 `running` 移到 `capacity = max_tasks - len(running)` 和 `claim_tasks` 之前，删除领取后的旧回收块；停止信号、`exit_when_idle`、`_maybe_settle`、租约、暂停/取消结算和并发上限未改。`app/tests/test_control_flow.py` 新增确定性回归，使用可控 sleep 代理逐轮步进单槽位 Worker。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync ruff check app experiments/perf/p1_longtask.py
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py runtime -q
python -m uv run --project app --extra dev --frozen --no-sync `
  python experiments/perf/p1_longtask.py `
  --evidence-dir /path/to/ai-ecom-crawler-evidence/experiments/perf/p1-longtask-20261220 `
  --run-label spec162-slot-r1 --scenario slot --trials 5
```

### 回归与语义

| 项目 | 观察 | 判定 |
| --- | --- | --- |
| 新确定性回归（修复前／后） | 修复前 `edc4571` 单用该用例失败：一次轮询唤醒后第二个任务仍 `QUEUED`；修复后通过，单次轮询唤醒内先回收再领取，两个任务均 `FINISHED` 且第二任务写出结果 | 通过 |
| `runtime` 组全量 | 169 项通过，耗时 28.349 秒；含 `test_control_flow` 24 项、`test_execution` 18 项、`test_lease` 7 项、`test_worker_quota` 4 项；既有暂停/继续、取消、过期租约接管、并发槽位、heartbeat 与 run_forever 行为保持 | 通过 |
| 静态检查 | `ruff check app experiments/perf/p1_longtask.py` 通过 | 通过 |

### 单槽位交接对照（n=5，`slot` 场景，同机同脚本）

| 分段（毫秒） | 修复前 `final-r3`：中位（范围） | 修复后 `spec162-slot-r1`：中位（范围） | 变化 |
| --- | ---: | ---: | --- |
| 完成提交→join 回收 | 489.2（476.3–498.9） | 497.3（486.0–501.3） | 仍约一个轮询周期，属预期 |
| 回收→下次领取调用开始 | 500.5（500.4–500.7） | 0.1（0.0–0.1） | 回收后同轮立即计算容量并领取 |
| 回收→下次领取返回 | 511.9（509.0–513.6） | 10.6（8.6–12.1） | 领取事务 8.6–12.1 ms |
| 完成提交→下次领取返回 | 1002.8（985.2–1009.6） | 507.9（498.1–510.8） | 节省约 495 ms（约 49%） |
| 领取→首次执行 | 0.4（0.3–0.6） | 0.4（0.3–0.6） | 不变 |
| 首次执行→首件提交 | 290.9（273.3–330.0） | 277.3（268.1–288.4） | 处理耗时同量级，不属交接 |
| 完成提交→首件提交 | 1294.3（1258.8–1340.0） | 778.7（776.3–799.6） | 节省约 516 ms |

证据在仓库外 `experiments/perf/p1-longtask-20261220/runs/final-r3/slot.json`（修复前）与 `runs/spec162-slot-r1/slot.json`（修复后）；其余目录不参与本项对照。剩余约 0.5 秒来自 Worker 休眠到下一次检查已结束线程的轮询相位，需要提交通知或更短轮询周期才能继续降低，仍按 [SPEC-159D](SPEC-159D.md) 暂缓，不在本切片改变轮询语义。

### 常驻入口

2026-12-20 执行 `python scripts/serve_dev.py restart` 让 8765 加载新代码并复核：`status` 显示代码 `015cb575` 与工作区一致；`/api/health` 返回 `status=ok`、`git.commit=015cb57581b2c8986b219f25a6455300203b0460`、`dirty=false`、`frontend.index_sha256=87a0d2e9827f67f3`、`mounted=true`、`worker=managed`。只读打开 `http://127.0.0.1:8765/workbench`，标题为“任务工作台 · 电商采集”、一级标题“采集工作台”，最近运行显示 1 行，控制台与页面错误 0；未向日常账本写入任务。

### 边界与回退

仅验证本机 Windows 回环夹具、单 Worker 顺序任务与现有 runtime 组；未重跑完整长任务浏览器对照、真实站点、多机或多 Worker 部署。修复不改变采集吞吐、并发上限、数据库或状态机；回退只需撤回 `worker.py` 循环顺序与新增回归测试，无数据迁移，旧证据保留。文档链接、示例与导出检查在提交前复核通过（315 文件、3321 条链接；示例与 docs ZIP 复核通过）。

2026-12-20 项目方验收通过。
