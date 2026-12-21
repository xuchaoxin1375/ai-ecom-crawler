---
title: 本地 fork 测试夹具完整读取请求体
spec_id: SPEC-140
document_type: spec
status: verified
owner: Codex
design: ../23-测试策略.md
updated: 2026-12-21
---

# SPEC-140 本地 fork 测试夹具完整读取请求体

针对 [SPEC-138](SPEC-138.md#验证记录) 两次串行失败，项目方授权单独修复本地模拟服务。生产客户端、重试、超时和协议不变。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 处理请求体并验证 | Codex | VERIFIED | `app/tests/test_harness.py` |
| T2 证据与交接 | Codex | VERIFIED | `docs/specs/SPEC-140.md`、`docs/specs/README.md`、`docs/15-交接.md` |

## 验收

- 先仅发 HTTP 头，后发完整 JSON。模拟服务收到完整请求体后才能记账并响应，验证原会话 ID 和 `before` 字段。
- 保留真实回环 HTTP 和现有状态断言。执行 harness 全模块和串行完整回归，并用后者恢复分片评估。执行 Ruff 与文档四项检查。

## 验证记录

2026-12-20，Windows、Python 3.13.13，基线 `9afa55e`。

- 用 `http.client.HTTPConnection` 连接回环地址的 `FakeHandler`。发送带正确鉴权和 Content-Length 的 fork 请求头，暂不发送 JSON。用 `select.select` 观察 350 ms。旧模拟服务直接返回 200 并记入会话。修改后观察期内没有响应或记录，补发 `{"before":null}` 后响应 200、会话 ID 为 `ses_fork`，记录中含原会话 ID 和完整 JSON。该人工分段实验未给日常测试增加固定等待。
- 原测试现在断言收到的会话 ID 与请求体。执行 `build -k test_harness. -q`，23 项通过，无跳过。另用 unittest 在同一进程重复构造并运行该 fork 用例 20 次，1.73 秒，全部通过，执行后未新增存活线程。Ruff 通过。
- 复跑此前失败的 `all --jobs 1 --record-timings -q`，1,204 项全部通过，无跳过。unittest 用时 261.13 秒，含启动 263.09 秒。耗时样本用于 [SPEC-138](SPEC-138.md#验证记录) 回算。已证实提前响应得到修复，单轮串行通过不能证明所有 Windows 断连都源于此。

## 本地验收复核

2026-12-21，基线 `2000207`，Windows、Python 3.13.13。用真实回环 HTTP 先发请求头，350 ms 内没有响应或 fork 记录。补发 `{"before":null}` 后返回 200 和 `ses_fork`，模拟服务记录原会话及完整 JSON。harness 模块 23 项和后端全量 1,289 项无跳过。

仓库外复跑日志见 `workbench/spec-followup-acceptance-20261221/`。
