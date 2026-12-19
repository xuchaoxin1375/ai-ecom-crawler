---
title: 后端分片成本复核与测试等待优化
spec_id: SPEC-138
document_type: spec
status: implemented
owner: Codex
design: ../23-测试策略.md
updated: 2026-12-20
---

# SPEC-138 后端分片成本复核与测试等待优化

承接 [SPEC-136](SPEC-136.md#后续计划)。先测量同一份源码实际花在哪些用例与夹具上，再决定是否更新分片权重。只调整离线验证，保留生产行为、测试断言、测试隔离、浏览器同分片、四进程上限和完整发现。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 串行采样与分片评估 | Codex | IMPLEMENTED | `app/tests/test-timings.json`（仅在对照通过后保留） |
| T2 本地 HTTP 夹具回收 | Codex | IMPLEMENTED | `app/tests/test_proxy_mihomo.py`、`app/tests/test_proxy_webshare.py`、`app/tests/test_proxy_metacubexd.py` |
| T3 证据与交接 | Codex | IMPLEMENTED | `docs/specs/SPEC-138.md`、`docs/specs/README.md`、`docs/15-交接.md`、`docs/23-测试策略.md` |

## 验收

- T1 在 `49714cb` 的后端源码上执行完整串行回归，核对旧表命中率、分片 ID、最慢分片及平均负载。先用新样本回算旧分片与理想均分的差距。若可消除的等待有限，保留原表。若要调整权重，先在相同快照交错实跑至少三轮，比较中位墙钟、最慢分片、跳过和进程残留。
- T2 核实本地服务器的关闭等待，优先复用现有夹具。对比相同用例集合耗时，检查异常路径、线程回收、跳过与遗留进程。若无收益或隔离被破坏，保留旧夹具。
- T3 记录测量口径和局限，执行 Ruff 和仓库文档四项检查。

## 验证记录

2026-12-20，Windows、Python 3.13.13。旧表命中 577 项、缺 624 项、失效 94 项。执行 [串行录制](../23-测试策略.md#后端测试怎么跑)，选中 1,201 项，命令 267.99 秒，模拟服务的 `test_adapter_starts_build_from_fork` 在调用 fork 时出错。未写入基准。单独 `build -k test_harness. -q` 23 项复测全过，未定位根因。此次失败不能作为权重调整依据。在 `993fcf0` 加 [SPEC-139](SPEC-139.md) 的 runner 改动后补采，1,204 项执行 260.19 秒，同一用例唯一报错。调用栈在读取 HTTP 响应状态行时出现 `ConnectionAbortedError [WinError 10053]`。`OpenCodeClient.fork_session` 会发 JSON，测试的 `FakeHandler.do_POST` 中 `/fork` 分支未读请求体就响应，是否造成断连待专项验证。当时暂停录制，由 [SPEC-140](SPEC-140.md) 单独修复。

三个代理模块改用已有的 `serve_http_fixture` 和 unittest 上下文清理。保留每例或每类的原始作用域，退出轮询从 500 ms 降为 50 ms。比较测试方法语法树，34 项测试体不变。两次执行 `api -k test_proxy_mihomo. -k test_proxy_webshare. -k test_proxy_metacubexd. -q` 均无跳过，unittest 9.94 → 2.75 秒，含启动 10.72 → 3.52 秒。基线与全量采样有短暂重叠，结果只反映本机单轮观察。连接不可达用例仍走真实超时。

用 `unittest.mock.patch.object` 令两个客户端构造失败，核对各自服务的文件描述符为 -1、线程集合恢复原值。两个面板测试类执行类级清理后也无新增存活线程。Ruff 通过。

### 修复后的分片评估

在 `24125bf` 对应的测试代码上，`all --jobs 1 --record-timings -q` 完整通过 1,204 项，无跳过，命令墙钟 263.09 秒。逐例记录与完整发现 ID 相同。按日常组汇总，`api` 510 项累计 130.72 秒，`build` 223 项 39.07 秒，`runtime` 160 项 46.80 秒，`quick` 49 项 0.09 秒。各组有交集，耗时不含进程启动及类级夹具。日常优先使用[按需并行](SPEC-139.md)。

读取旧表与本次样本，分别对同一 `load_suite("all", [])` 调用 `split_full_suite` 和 `parallel_plan`，检查无重复、无遗漏，再用样本对分片内 ID 求和。旧表命中 577 项，缺 627 项，94 项失效。

| 方案 | 各片累计秒数 | 最慢片 | 平均 |
| --- | --- | --- | --- |
| 原权重 | 78.12、58.52、58.91、65.45 | 78.12 | 65.25 |
| 按本轮串行耗时配平 | 65.25、65.25、65.25、65.25 | 65.25 | 65.25 |

**本轮保留原表。** 表格为同一串行样本上的回算，未计并发争用。直接用新表存在可复现的问题。构建模块 83 项实测累计 34.23 秒，`_MODULE_SECONDS` 的旧总额为 163 秒。把一个没有记录的新 ID 加入该模块，`_module_estimates` 会分给它全部余额 128.77 秒。新增两项时每项仍为 64.38 秒。这样会让一次普通加测破坏配平。

下一轮先为缺失用例设计稳健的模块内估时，覆盖零样本、少量样本和用例增删，再交错实跑基线与候选至少三轮。本次没有改变调度权重，未启动六轮对照，不能将 12.87 秒差值计为全量提速。
