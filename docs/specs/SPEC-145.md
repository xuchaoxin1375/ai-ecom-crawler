---
title: 代理健康检查测试隔离连接等待
spec_id: SPEC-145
document_type: spec
status: implemented
owner: Codex
design: ../23-测试策略.md
updated: 2026-12-20
---

# SPEC-145 代理健康检查测试隔离连接等待

承接 [SPEC-138](SPEC-138.md) 代理夹具优化。Windows 上实例匹配分支重复消耗 TCP 拒连等待，非回环地址也可能产生实际连接。沿用 unittest 与标准库 socket，只改测试。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 隔离连接失败与复核真实回环 | Codex | IMPLEMENTED | `app/tests/test_proxy_health.py` |
| T2 证据与交接 | Codex | IMPLEMENTED | `docs/specs/SPEC-145.md`、`docs/specs/README.md`、`docs/15-交接.md` |

## 验收

保留所有用例 ID、真实回环成功和失败探测、错误转换、实例匹配、启动条件及 Webshare 恢复断言。非回环地址不发起实际连接。仅在业务分支模拟 socket 失败，生产超时、测试选择及调度不变。比较模块耗时与真实连接数，运行定向测试、Ruff 和文档检查。

## 验证记录

2026-12-20，Windows。对照 `3ae891c` 的测试类和方法，14 项 ID 一致。基线的非回环探测由计数包装器直接返回超时，避免发出外部连接。其余连接转调真实 socket。

- Python 3.13.13，`unittest` 运行该模块的时间从 10.202 秒降至 0.174 秒。基线有 9 次真实回环连接，其中 6 次实例匹配探测各等待约 1.5 秒。新实现保留两次真实成功连接和一次真实失败连接。失败用例持有已绑定但未监听的端口，给此次探测 100 毫秒，避免释放后被其他进程占用。生产默认值不变。
- 实例匹配场景只替换 `socket.create_connection`，继续执行 URL 解析、超时与拒连错误转换、实例发现、Webshare 配置读取和启动条件判断。非回环检查使用与模拟实例相同的端口，另测回环未知端口。新实现无实际外部连接。
- `api -k test_proxy_health. -k test_proxy_service. -q` 34 项通过，合计 0.394 秒，健康检查模块 0.210 秒。Python 3.11.18 定向 `api -k test_proxy_health. -q` 14 项通过，0.196 秒。均无跳过，Ruff 通过。本次只改独立测试，未重复执行全量。原耗时表仍会高估本模块，下一次按 [配平策略](SPEC-141.md) 统一校准时再更新。串行节省不等于并行墙钟收益。
