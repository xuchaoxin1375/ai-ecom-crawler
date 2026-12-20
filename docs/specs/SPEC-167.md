---
title: P2 异步浏览器 actor 复用与隔离回收
spec_id: SPEC-167
document_type: spec
status: implemented
owner: OpenCode
design: ../136-生产性能改进计划.md
updated: 2026-12-21
---

# SPEC-167 P2 异步浏览器 actor 复用与隔离回收

承接 [P2](../136-生产性能改进计划.md#p2-浏览器采集与回收) 的浏览器复用评估。基线 `c678fd1`。现有 Worker 每个任务启动新线程，而 Patchright 同步 API 绑定创建它的线程与事件循环；跨任务复用同步连接会出现 `Playwright connection closed`。本切片按项目方确认方向，用隔离实验评估「专用事件循环线程持有唯一 `async_playwright` 与浏览器、任务线程通过线程安全 façade 操作、每任务独立 `BrowserContext`」的复用方案，并验证状态隔离与资源回收。只新增实验脚本和文档，不改生产代码。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 异步 actor 复用实验 | OpenCode | IMPLEMENTED | `experiments/perf/p2_reuse.py`、`experiments/perf/README.md` |
| T2 证据、结论与交接 | OpenCode | IMPLEMENTED | 本页、`docs/specs/README.md`、`docs/136-生产性能改进计划.md`、`docs/15-交接.md` |

## 验收

- 同一夹具与三任务顺序输入下，比较逐任务新建浏览器（生产基线）与异步 actor 单浏览器 + 每任务独立 context；各三轮交错，记录任务总耗时、试次总耗时、首件提交、池启动/关闭、每任务 context 创建/关闭、浏览器启动/关闭次数、请求与回收。
- 状态隔离：任务 A 写入 cookie、localStorage、sessionStorage 并加载带 `Cache-Control` 的脚本；任务 B、C 在全新 context 中必须读不到 A 的 cookie/storage，且缓存脚本各自请求并得到新内容（服务端命中 3 次、token 分别 hit-1/hit-2/hit-3）。
- 资源回收：每任务结束 active context 清零，任务资源表无残留；池关闭前埋一个泄漏 context，池关闭必须关闭它并清理浏览器、Playwright、profile 目录、子进程、端口与临时目录。出现残留、缺件或隔离失败即拒绝。
- 候选只在实验进程内替换 fetcher factory；不改生产契约/默认值，不访问真实站点。

## 验证记录

2026-12-21，Windows 11、Python 3.13.13、Chrome/156.0.8078.4 无头、基线 `c678fd1`。入口为 `tests.test_browser_actions` 的 `fixture_server`、`RULE_TEMPLATE` 与 `run_and_export`，三任务各 6 个商品，`settle_ms: 0`、单次尝试、`per_domain_rps=50`（运行时夹到 10 rps）。异步 actor 在专用线程运行 `asyncio` 事件循环与 `async_playwright()`，池启动一次 `chromium.launch`；任务线程通过 `run_coroutine_threadsafe` 同步等待每次 open/fetch/close，每任务新建/关闭独立 `BrowserContext`，页面路由与推进逻辑按生产语义实现。原始证据为仓库外 `experiments/perf/p2-reuse-20261221/async-final-r1.ndjson`，三轮交错共 6 行，全部商品正确、隔离通过、`cleanup=true`。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p2_reuse.py --trials 3 --output /path/to/ai-ecom-crawler-evidence/experiments/perf/p2-reuse-20261221/async-final-r1.ndjson
python -m uv run --project app --extra dev --frozen --no-sync ruff check experiments/perf/p2_reuse.py
```

浏览器动作组沿用同一轮 7 项通过（19.706 秒，见 `SPEC-165` 验证记录），脚本 `ruff` 通过。

### 复用收益（三轮交错，中位数）

| 指标 | 逐任务浏览器基线 | 异步 actor 复用 | 变化 |
| --- | ---: | ---: | --- |
| 三任务总耗时（任务墙钟） | 7470.7 ms（7076.5–7473.2） | 3907.4 ms（3893.5–3909.8） | −3563.3 ms（约 −47.7%） |
| 试次总耗时（含池启动/关闭） | 7516.7 ms（7123.4–7519.5） | 4359.3 ms（4344.5–4371.2） | −3157.4 ms（约 −42.0%） |
| 每任务首件提交平均 | 1515.9 ms | 573.8 ms | 约 2.6 倍更快 |
| 浏览器启动／关闭次数 | 3／3 | 0／0 次 `BrowserFetcher`；池启动 1 次、关闭 1 次 | 每任务不再冷启动 |
| 启动总耗时 | 每任务约 811 ms，合计约 2433 ms | 池启动中位 299.5 ms（`playwright_start` 229.8–243.5、`browser_launch` 63.1–69.4）；每任务 context 创建中位 36.2 ms，三任务合计约 120.5 ms | 三任务节省约 2.0 秒 |
| 关闭总耗时 | 每任务约 202–320 ms，合计中位 633.8 ms | 池关闭中位 53.0 ms（`browser_close` 27.4–49.3、`playwright_stop` 14.6–15.4）；每任务 context 关闭中位 5.6 ms，合计约 18.0 ms | 三任务节省约 0.56 秒 |
| 服务端请求数 | 30 | 30 | 商品与列表集合一致 |

收益来自单任务冷启动/退出约 1.0 秒被一次池启动/关闭（约 0.35 秒）加每任务约 0.04 秒 context 创建/关闭替代；任务越多、单任务浏览器阶段越短，收益越明显；若任务主要耗时在限速或慢网，端到端比例会下降。首件提交提前同样来自浏览器就绪不再排在每个任务前。

### 隔离与回收

- **状态隔离**：三轮均观察到任务 A 的 `cookie=owner=a`、`local=a`、`session=a`、脚本 token `hit-1`；任务 B/C 的 cookie、localStorage、sessionStorage 均为空，token 分别为 `hit-2`、`hit-3`，`/cached.js` 服务端命中 3 次，说明新 context 未共享 cookie/storage/缓存。
- **任务级回收**：每个任务结束后 active context 为 0，任务资源表残留为 0；三任务各提交 6 个唯一商品，停止原因均为 `BUTTON_GONE`，与基线相同。
- **池级回收**：每轮在关闭前额外创建一个未关闭 context 模拟泄漏，池关闭时 `leaked_contexts_closed=1`；`browser.close` 与 `playwright.stop` 后浏览器 profile 临时目录（如 `playwright_chromiumdev_profile-*`）与仓库外证据临时目录均不存在，额外子进程为 0，调试/夹具端口均关闭。池启动与关闭各仅一次，无端口、profile 或任务资源残留。
- **边界与未决**：实验使用 Playwright 异步 API 的托管启动（`chromium.launch`），浏览器进程 PID 为实验侧 `psutil` 发现值，未注册进生产 `task_resources`；生产化必须设计 worker/pool 级进程与 profile 资源登记、worker 退出/崩溃后的孤儿回收、池重启与配置键隔离（proxy/headless/executable/locale/timezone/UA 不同不能无条件共享），并补暂停/取消/超时/多任务并发与 `max_browser_tasks` 槽位语义测试。实验只覆盖顺序任务、本地回环夹具和无头 Chromium，未测真实站点、慢网、多 Worker 或 Linux；异步 actor 仍保持任务内浏览器调用串行，不改变限速、抽取与账本写入语义。
- **决定**：异步浏览器 actor 方向可行且收益明确，建议另立生产规格实现 worker 级浏览器池、资源回收与确定性回归；在规格确认前不改生产默认值或生命周期代码。同步 API 跨线程复用不可行，同步「复用进程 + 每任务重建连接」仅改善部分冷启动成本，作为对照背景不在本切片继续。
