---
title: P1-D 托管 Worker 领取等待评估
spec_id: SPEC-159D
document_type: spec
status: implemented
owner: OpenCode
design: ../137-工作台采集进度与操作反馈改进计划.md
updated: 2026-12-20
---

# SPEC-159D P1-D 托管 Worker 领取等待评估

独立评估，可与前端开发分开。依据 [P0 实测](SPEC-158.md#验证记录)，先解释约 470 ms 的领取等待。仅允许在实验目录验证假设。生产代码、数据库、运行状态、限速和已有 P0 脚本保持不变。

## 任务与边界

按[派发顺序](../137-工作台采集进度与操作反馈改进计划.md#如何派发)确认授权和依赖。表内 `P/` 表示 `experiments/perf/`。表内尚不存在的文件可按需创建。

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 隔离测量与可选对照 | OpenCode | IMPLEMENTED | `P/p1_worker_wakeup.py`、`P/p1_worker_wakeup.md` |
| T2 证据与取舍 | OpenCode | IMPLEMENTED | `docs/specs/SPEC-159D.md` |

## 验收

- **D-1** 沿 `runtime/worker.py` 的 `run_forever`、`_run_loop` 和 `claim_tasks` 核对当前调度。分开测新任务入队、暂停后继续、无可用槽位和外部进程入队。分别打点事务提交、领取、首件提交，记录入队相对休眠周期的位置。
- **D-2** 先排除槽位、代理门禁、启动和限速。若空闲时领取等待稳定占用明显时间，可在实验中比较“提交后通知本进程并保留超时唤醒”。若证据不支持，说明原因后停止，无需制作原型。
- **D-3** 若做原型，覆盖通知早到、重复或丢失、并发入队、满槽后释放、服务关闭及外部提交。验证租约、并发上限、重复领取、暂停和取消语义、商品集合及导出。对比空闲检查次数、CPU、账本写等待和首件时间。
- **D-4** 给出继续或暂缓结论，说明实现与维护成本、预期可见收益、复审条件及如何撤回。不能用更快的 HTTP 回执或一次碰巧赶上的调度周期证明 Worker 已加速。

## 验证与回退

复用 `experiments/perf/p0_baseline.py` 的输入和隔离方式，按[复测方法](../137-工作台采集进度与操作反馈改进计划.md#复测与记录)交错测量。跑 [136](../136-生产性能改进计划.md#定向验证入口) 控制恢复组。脚本退出要回收线程、子进程和临时账本。回退只需停用实验。生产接入另立规格。

## 验证记录

### 复跑入口与证据

```powershell
python -m uv run --project app --extra dev --frozen --no-sync `
  python experiments/perf/p1_worker_wakeup.py `
  --evidence-dir /path/to/ai-ecom-crawler-evidence/experiments/perf/p1-worker-wakeup-20261220 `
  --run-label evidence-r1
```

脚本只使用临时 SQLite 账本、回环夹具、临时端口、临时 Worker 线程与独立子进程，证据目录须在仓库外；每次结束后停止并校验 worker 线程退出、删除临时目录。原始证据在 `experiments/perf/p1-worker-wakeup-20261220/runs/evidence-r1/`（`new.json`、`resume.json`、`slot.json`、`external.json`、`compare.json`、`prototype.json`、`summary.json`），细节与表格见 `experiments/perf/p1_worker_wakeup.md`。`ruff check experiments/perf/p1_worker_wakeup.py` 通过。生产代码、数据库与 P0 脚本未改，未运行后端测试。

### 逐项验收

| AC 与场景 | 输入、前后版本与命令 | 独立预期 | 观察值、样本量和代价 | 证据位置与判定 |
| --- | --- | --- | --- | --- |
| D-1 调度核对与四类提交测点 | 阅读 `worker.py` 的 `run_forever`/`_run_loop`/`claim_tasks`；`p1_worker_wakeup.py` 的 `new`（8 相位）、`resume`（4 相位）、`slot`（3 轮）、`external`（3 相位）；临时账本与夹具 10rps | 分开事务提交、领取、首件提交；记录入队相对 0.5s 休眠周期；区分新任务、暂停继续、无槽位与外部进程 | 新任务提交→领取 179.5–629.3ms（中位 398.6ms；头 6 个相位符合 0.5s 休眠，后 2 个因“先 claim 后回收线程”多等一周期），领取→首件 264–311ms；暂停继续提交→领取 76.2–448.0ms（中位 262.6ms），领取→下一件 157.6–205.3ms；唯一槽位释放→第二任务领取 981.4–1003.1ms（中位 988.9ms），其中槽位释放后接近两次休眠；外部进程提交→领取 127.7–474.0ms（中位 326.7ms）。空闲 1.5s `claim_tasks` 调用 2 次 | `new/resume/slot/external.json`；`run_loop` 先 claim 后回收线程是槽位释放约 1s 延迟来源；领取延迟非首件处理（领取→首件稳定约 0.27s）。通过（首轮样本，未声明 P95） |
| D-2 排除项与通知原型对照 | 同夹具无代理门禁、无浏览器槽位、单 Worker `max_tasks=1`；`compare` 场景用独立新 worker，同 5 个相位交错测超时唤醒与提交后通知；`prototype` 的暂停/继续、取消、并发、关闭与外部提交 | 先排除槽位/启动/限速；若空闲领取等待明显再在实验内比较“提交后通知 + 保留超时唤醒”，比较空闲检查、CPU、写等待与首件时间 | 超时基线提交→领取 76.6–491.4ms（中位 239.7ms）；通知原型 5.4–7.9ms（中位 6.6ms），节省约 0.23–0.48s；领取→首件两侧均 273–341ms 无加速。空闲 1.5s 两侧均 2 次 claim 调用，CPU 单样本 15.6/31.2ms（噪声级），claim 事务累计 6.3/9.3ms，单任务 claim/mark/update 事务累计同量级（未观察到额外写等待） | `compare.json`、`prototype.json`。生产未改；原型只在实验脚本内；通过 |
| D-3 原型语义 | `prototype` 场景：提前/重复通知、并发入队与 `max_tasks=1` 槽位释放、暂停→继续、取消、外部进程无通知降级、停止信号 + 通知关闭；导出核对 `products.csv` 行数 | 通知早到/重复不丢不空转；并发上限与无重复领取；丢失通知靠超时；暂停/取消/商品集合/导出语义不变；关闭可及时退出 | 提前+重复通知只 1 次 claim 调用；单任务领取 1 次、导出 1 行；并发任务第二个在首个 `FINISHED` 后才领取、首任务 2 件导出 2 行；暂停后继续领取 2 次、完成 3 件、导出 3 行；取消后终态 `CANCELLED`、只提交 1 件且 150ms 无后续提交；外部无通知回退 288ms 领取完成；关闭 18.4ms 内线程退出；数据库累计耗时与基线同量级 | `prototype.json`；沿用生产 claim/租约代码，单 worker 无重复领取。未注入租约过期/崩溃接管或持续写竞争，见未验证边界；通过 |
| D-4 取舍结论 | 汇总 D-1 至 D-3 证据 | 给出继续/暂缓、成本、预期收益、复审条件与撤回方式；不以 HTTP 回执或偶尔相位证明加速 | **暂缓生产接入**：同进程提交/继续的 0.23–0.49s 收益仅覆盖 API 与 Worker 同进程场景，外部进程/多实例不受益；槽位释放后约 1s 的回收顺序问题需另立调度改造；10 件任务收益约 15%–25% 墙钟、100 件约 2%–4%，不改变采集吞吐。复审条件：短任务首件/恢复延迟成为明确目标或槽位释放约 1s 等待成为真实痛点；届时另立生产规格并保留超时降级与回滚。撤回：生产未改，停止实验脚本即可 | `p1_worker_wakeup.md`、`compare.json`、`prototype.json`、`slot.json`；结论为暂缓，不引入生产调度机制；通过 |

### 未验证范围

- 本机 Windows、临时 SQLite 账本、回环夹具、单 Worker/单进程；未测真实网络、浏览器槽位、代理门禁、多 Worker/多进程部署或持续写压力。
- CPU 为单次 `process_time` 样本，受进程其他线程影响；数据库耗时为 claim/mark/update 方法累计，不是并发锁等待直方图；延后到生产规格前需在并发写/长任务下补测。
- 原型未实现生产级通知封装、跨进程失效、租约过期/崩溃接管和取消后的信号清理；仅验证了实验内的基本语义与回退路径。
