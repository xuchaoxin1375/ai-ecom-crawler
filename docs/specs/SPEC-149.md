---
title: 适配器超时、构建预算和租约测试提速
spec_id: SPEC-149
document_type: spec
status: implemented
owner: Codex
design: ../23-测试策略.md
updated: 2026-12-20
---

# SPEC-149 适配器超时、构建预算和租约测试提速

按[测试优化指导](../23-测试策略.md#怎样判断测试优化值得做)减少重复等待。沿用 unittest、受控时钟、真实线程、子进程和 SQLite。不调整生产时间预算、调度、账本格式或并发上限，不重录分片权重。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 适配器退出宽限期和真实回收 | Codex | IMPLEMENTED | `app/src/ecom_crawler/runtime/runner.py` 仅提取现有 5 秒宽限常量、`app/tests/test_hybrid.py` |
| T2 构建时限、心跳续租与接管 | Codex | IMPLEMENTED | `app/tests/test_builds.py`、`app/tests/test_control_flow.py` |
| T3 验证与交接 | Codex | IMPLEMENTED | `docs/specs/SPEC-149.md`、`docs/specs/README.md`、`docs/15-交接.md` |

## 验收

- 挂起夹具只去除额外退出宽限，仍由真实子进程等待预算到期。保留超时分类、部分输出、进程及配置目录清理。生产默认与超时后回收上限不变。
- 单构建预算胜过较短默认值，超过自身上限仍会分离会话。保留真实单轮和总时限的回归。
- 真实心跳线程更新 SQLite。跨过初始截止时间后仍属原租约，失联任务仍能接管。测试时钟限定在对应模块，超时兜底、线程回收使用真实时间。
- 比较相同六项的前后用时，复核用例集合、资源残留和关键反例。执行受影响模块、Ruff 和文档检查。改动涉及应用运行时与构建两个分组，非测试运行器或共享测试基础设施。

## 验证记录

2026-12-20，Windows，Python 3.13.13。基线 `10e8f29`。用后端入口 `all --jobs 1 -q` 加六个 `-k` 分别选择下列测试，在相同机器和依赖下各测一轮。表内为 unittest 秒数，未计命令启动。

| 用例 | 原实现 | 调整后 |
| --- | ---: | ---: |
| `test_adapter_timeout_is_bounded` | 6.568 | 1.513 |
| `test_per_build_budget_overrides_shorter_global_default` | 2.152 | 0.177 |
| `test_per_build_wall_clock_budget_times_out` | 1.183 | 1.173 |
| `test_total_wall_clock_budget_overrides_initial_turn_budget` | 1.166 | 1.198 |
| `test_worker_heartbeat_keeps_lease_alive` | 1.929 | 0.694 |
| `test_worker_takes_over_expired_task` | 0.741 | 0.531 |
| 六项合计 | 13.740 | 5.287 |

- **适配器**。仅在挂起用例中把退出宽限设为零。实际启动子进程并读取其提供的 PID 和启动事件，验证超时分类、进程结束、目录清理与账本资源释放。另用包装原方法的计数器观察两例的 `communicate`，依次为挂起时限 1 秒、终止后收尾上限 5 秒、正常适配器 20 秒预算加 5 秒宽限。正常用例仍取到三个商品，测试结束无新增线程或子进程。
- **构建**。让观察线程按轮询间隔推进模块内时钟，越过全局 1 秒限制后核对仍在运行，达到单次 4 秒预算后核对预算失败并分离会话，未取消。单轮超时和总时限仍用真实时间。
- **租约**。真实心跳线程分别在账本时间前进 0.6、1.2 秒后续租。核对原期限、续租时间、所有者、令牌和最终任务状态。接管用例只回拨失联方领取时刻，并确认租约已过期。
- **反向验证**。进程内模拟续租返回成功但不写账本、丢弃显式构建时限，两项测试均能拒绝。首次模拟时发现租约校验仍用系统时间，导致重复接管及清理期间的数据库错误。改为读写和有效性检查共用受控时钟，重测两种故障均按预期被断言捕获，无后台异常、线程或子进程残留。
- **回归**。前后测试类与方法集合一致。运行 `all -k test_hybrid. -k test_builds. -k test_control_flow. --jobs 4 -q`，三模块分别 8、83、23 项，Python 3.13 用时 13.11 秒。Python 3.11 同范围 13.89 秒通过，随后将临时目录预期路径改用绝对解析以兼容符号链接。未改选择范围。Ruff 通过。

上述节省是定向串行观察。全量并行收益另看最慢分片，不能直接减去六项合计差值。
