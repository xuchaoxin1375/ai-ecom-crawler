---
title: P2 浏览器冷启动与退出成本拆分
spec_id: SPEC-166
document_type: spec
status: verified
owner: OpenCode
design: ../136-生产性能改进计划.md
updated: 2026-12-21
---

# SPEC-166 P2 浏览器冷启动与退出成本拆分

承接 [P2](../136-生产性能改进计划.md#p2-浏览器采集与回收) 的「研究浏览器冷启动与退出成本」。基线 `c678fd1`，只新增隔离测量脚本与文档，不修改生产代码。目标是拆清每次约 1 秒的启动与退出构成，并判断是否存在不牺牲正确性的独立优化空间。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 生命周期测量脚本 | OpenCode | VERIFIED | `experiments/perf/p2_lifecycle.py`、`experiments/perf/README.md` |
| T2 证据、结论与交接 | OpenCode | VERIFIED | 本页、`docs/specs/README.md`、`docs/136-生产性能改进计划.md`、`docs/15-交接.md` |

## 验收

- 在同一本地夹具任务上给 `BrowserFetcher._start` 与 `_shutdown` 打点，记录启动/退出总耗时及各内部阶段（Playwright 驱动、Chromium 进程、DevTools 就绪、CDP 连接、页面配置、CDP 关闭、停止驱动、进程终止、目录与资源清理），并核对商品集合、启动次数、请求与回收。
- 至少各测五轮，保留逐轮值、中位数与范围；各阶段与总耗时相互核对。记录候选策略的收益、清理结果与语义代价；出现缺件、残留进程/端口/临时目录或非预期结果即拒绝。
- 只做进程内隔离候选（按 stderr 就绪信号提前连接、跳过多余 CDP 关闭及两者组合），不改生产默认值、不引入新依赖。

## 验证记录

2026-12-21 原始证据复核。复核 `baseline-r1.ndjson` 5 轮与 `candidates-r2.ndjson` 20 轮。各策略交错记录数量一致，商品集合均符合预期，所有轮次 `cleanup=true`。

2026-12-21，Windows 11、Python 3.13.13、Chrome/156.0.8078.4 无头、基线 `c678fd1`。规则为同步点击夹具，`settle_ms: 0`，六个商品，单次任务、`max_attempts=1`、`per_domain_rps=50`（运行时夹到 10 rps）。正式证据为仓库外 `experiments/perf/p2-lifecycle-20261221/baseline-r1.ndjson`（基线 5 轮）与 `candidates-r2.ndjson`（基线、`stderr_ready`、`fast_shutdown`、`combined` 各 5 轮交错）；`candidates-r1.ndjson` 有一次任务总耗时 22 秒的宿主异常离群值，不参与结论。各策略 5/5 商品正确且 `cleanup=true`；阶段和与总耗时残差不超过 0.6 ms。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p2_lifecycle.py --trials 5 --output /path/to/ai-ecom-crawler-evidence/experiments/perf/p2-lifecycle-20261221/baseline-r1.ndjson
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p2_lifecycle.py --trials 5 --output /path/to/ai-ecom-crawler-evidence/experiments/perf/p2-lifecycle-20261221/candidates-r2.ndjson
python -m uv run --project app --extra dev --frozen --no-sync ruff check experiments/perf/p2_lifecycle.py
```

浏览器动作组沿用同一轮 7 项通过（19.706 秒，见 `SPEC-165` 验证记录），脚本 `ruff` 通过。

### 启动与退出构成（基线）

`candidates-r2` 中基线 5 轮中位：启动 808.4 ms（范围 798.6–817.1），退出 208.5 ms（199.5–336.4）；`baseline-r1` 基线 5 轮中位：启动 802.2 ms，退出 297.5 ms。退出时间受 `browser.close()` 双峰耗时影响（约 5 ms 或约 109 ms），两轮证据都出现两种模式。

| 启动阶段 | 中位 ms | 退出阶段 | 中位 ms |
| --- | ---: | --- | ---: |
| `playwright_start` | 234.8 | `page_close` | 13.4 |
| `wait_devtools` | 515.6 | `browser_close` | 5.4（双峰，另一模式约 109） |
| `connect_cdp` | 26.5 | `playwright_stop` | 17.0 |
| `configure_page` | 7.1 | `terminate_process`（Windows `taskkill`） | 116.9 |
| 解析/端口/临时目录/启动与资源注册合计约 23 | — | `proc_wait` | 17.4 |
| — | — | `remove_profile` | 17.2 |
| — | — | 两次 `store_remove_resource` 合计 | 21.1 |

启动主要成本是 `wait_devtools`（约 64%）。当前实现在 Chromium 进程启动后立即请求 `/json/version`，本机回环端口尚未监听时首次连接会阻塞到浏览器就绪（约 514–522 ms），期间没有显式 `time.sleep`；Chromium 实际输出 `DevTools listening on ws://...` 的时间在 `Popen` 后约 149–176 ms。退出主要成本是 CDP 关闭、`taskkill` 子进程、驱动停止与 profile/资源清理。

### 隔离候选

| 策略 | 启动中位（范围）ms | 退出中位（范围）ms | 关键观察 | 判定 |
| --- | ---: | ---: | --- | --- |
| 基线 | 808.4（798.6–817.1） | 208.5（199.5–336.4） | 等待 DevTools 514–522 ms | 对照 |
| `stderr_ready` | 568.7（542.7–654.5） | 231.7（194.8–339.4） | 先读 stderr 的 DevTools 行再直接 `connect_over_cdp`；等待降到约 146.5 ms，但连接从 26.5 升到 144.0 ms；启动省约 240 ms | 有收益；版本号格式需兼容；未改生产 |
| `fast_shutdown` | 810.3（802.4–822.5） | 162.6（157.7–168.4） | 跳过 `page.close`/`browser.close`，直接终止进程并停止驱动；比基线中位省约 46 ms，最坏轮省更多 | 收益不稳定且放弃优雅关闭，不建议单独采用 |
| `combined` | 625.6（547.7–677.3） | 170.6（163.8–235.5） | 5/5 通过；启动波动较大，未稳定优于 `stderr_ready`，收益不严格相加 | 留作后续 actor 方向参考 |

- `stderr_ready` 需要处理子进程 stderr 管道并持续排空，否则可能阻塞；本实验用后台线程读取并在关闭时回收，5 轮线程均已退出，无遗留子进程、端口或临时目录。`browser.version`/版本字段格式与现有 `Chrome/...` 不同，生产化需保留原有字段格式或继续用兼容探测。
- `fast_shutdown` 跳过 CDP 关闭后仍以 `taskkill /T /F` 清进程树、停止 Playwright、删除 temp/profile 并清理资源行，5 轮清理通过；但放弃正常页面/浏览器关闭语义，对以后可能复用浏览器、捕获页面状态或优雅退出不友好，不单独推荐。
- 结论：当前单任务启动与退出合计约 1.0 秒（启动约 0.8 秒、退出约 0.2–0.3 秒）。独立启动优化可省约 0.24 秒但幅度有限；真正更大收益是把浏览器提升到 worker/pool 级跨任务复用，见 [SPEC-167](SPEC-167.md)。本切片不修改生产代码。
- 边界：仅本机 Windows 回环夹具与无头 Chrome 156；未测真实站点、慢网、有头浏览器、系统 Chrome/Edge、Linux/macOS 或其他 Chrome 版本。`DevTools listening` 行与回环连接阻塞行为需在其他平台复核；审批后将按生产规格实现并补回归。
