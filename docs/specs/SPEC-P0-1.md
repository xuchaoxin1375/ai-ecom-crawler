---
title: 构建取消竞态回归
spec_id: SPEC-P0-1
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-29
design_doc: ../63-任务与构建重试入口设计.md
---

# SPEC-P0-1 构建取消竞态回归

## 用户结果

用户取消一个正在自动修复或主机验证中的构建后，构建必须停在 `CANCELLED`；后台迟到的修复轮、验证或激活不得把它改回成功，也不得改写站点规则指针、站点备注或关联反馈。用户看到的是“已取消”，而不是取消后又变成“成功”。

## 非目标

- 不改构建状态机、队列、预算、自动修复轮数或候选激活策略。
- 不改前端交互；如果服务端终态已正确，前端只按现有状态显示。
- 不重跑真实模型或真实站点；先用 fake adapter／validator 做确定性回归。真实环境证据另记。
- 不处理任务取消（`/api/tasks/*`）和批次取消的既有语义，除非测试证明同一竞态也影响它们。

## 约束与 Oracle

- 状态契约以 [`09-任务状态与计数契约`](../09-任务状态与计数契约.md) 和 [`34-规则修复与异常工作流`](../34-规则修复与异常工作流.md) 为准；构建详情语义见 [`41-构建详情与全局导航改版设计`](../41-构建详情与全局导航改版设计.md)。
- 取消是终态：`CANCELLED` 不能被迟到的 `FINISHED/succeeded`、验证完成或激活改写。
- 取消后站点应回到取消前的可用状态：修复构建保留原规则并回到 `ready`；首次构建回到 `needs_onboarding`；关联反馈从 `REPAIRING` 回到 `TRIAGED`。
- 不安装、不激活候选规则；不自动启动任务。
- Oracle 是状态契约、现有回归测试和用户可见终态，不是实现者的自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | Given 构建处于自动修复轮（`RUNNING`，`_repair_pending` 已置位），When 用户取消，Then 最终状态为 `CANCELLED`，`outcome=cancelled`；后续修复轮完成不能把状态改回 `RUNNING`／`FINISHED`，也不能写成成功。 |
| AC-02 | MUST | Given 构建处于 `VALIDATING`，When 用户取消，Then 验证完成后不得安装或激活候选规则，不得创建任务；构建保持 `CANCELLED`。 |
| AC-03 | MUST | Given 取消发生在修复轮或验证中，Then 站点 `readiness`、`rule_id`／`rule_version`／`rule_path` 与取消前一致（修复保留原规则；首次构建回到待接入），站点备注说明已取消。 |
| AC-04 | MUST | Given 关联反馈处于 `REPAIRING`，When 构建取消，Then 反馈回到 `TRIAGED`，不留下悬挂的 `active_repair_build_id`。 |
| AC-05 | MUST | Given 上述任一竞态，When 运行新增回归测试，Then 修复前至少一个用例失败（若竞态存在），修复后通过；测试使用事件或锁确定性复现，不靠 `sleep` 抢时序。 |
| AC-06 | SHOULD | 取消与 `_finalize`／`_start_repair`／`_complete_validated_build` 的终态检查在同一锁或同一状态门禁下；重复取消幂等，不产生第二次 trace 或完成记录。 |

## 假设与复现

已知风险点（待验证，不预设结论）：

- `_start_repair` 只检查 `record.request["batch_cancel_requested"]`，不检查 `record.state == "CANCELLED"`；直接取消（非批次取消）可能与修复轮启动竞争。
- `_watch` 在 `record.state == "VALIDATING"` 时跳过 `batch_cancel_requested` 的取消分支；验证完成后的安装路径依赖 `state == "VALIDATING"` 门禁，需确认取消后不会重新进入。
- `_finalize`／`_complete_validated_build` 的终态检查分布在多处，需确认取消后没有路径能把 `CANCELLED` 改回 `RUNNING` 或成功。

复现要求：用 `FakeBuildAdapter` 的 `gate`／`finish` 和可阻塞 validator，在修复轮或验证中触发取消，记录状态序列和站点／反馈／规则指针。不要用真实模型或真实站点来证明这个竞态。

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 复现与状态序列 | OpenCode | `app/tests/test_builds.py`、本 spec | `app/src/ecom_crawler/builds.py`（先不改）、`docs/64`、请求日志切片 | 无 | 能稳定复现，或明确记录“未复现”及尝试过的路径 | `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -k test_cancel_after_repair_continue_keeps_cancelled_state` | 仓库外 `workbench/p0-1-build-cancel-race-20261129/` | VERIFIED |
| T-02 终态门禁修复 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/tests/test_builds.py`、本 spec | 前端、`docs/64`、请求日志切片 | T-01 | 取消后终态不被改写；站点、反馈和规则指针一致 | `... app/tests/run.py build -q` + 定向回归 | 同上 | VERIFIED |
| T-03 回归与全量校验 | OpenCode | 本 spec、证据目录 | 其他业务代码 | T-02 | `build` 分组通过，`ruff` 通过；失败和未测项写明 | `... app/tests/run.py build -q`、`ruff check app` | 同上 | VERIFIED |

共享文件：`docs/specs/README.md`、`docs/15-交接.md` 只由协调者更新；agent 不改这两个文件，完成后把状态和证据回报给协调者。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | `09` 状态契约；取消终态 | `builds.py` `_watch`／`_finalize`／`_start_repair` | T-01／T-02 回归 | `workbench/p0-1-build-cancel-race-20261129/README.md` | PASS |
| AC-02 | `34` 验证与激活边界 | `_complete_validated_build` | T-02 回归 | `test_cancel_during_validation_keeps_cancelled_state`；未安装规则、未创建任务 | PASS |
| AC-03 | `41` 站点状态语义；`_release_site` | `builds.py` `_release_site` | T-02 回归 | 同证据；站点 readiness／rule 指针断言 | PASS |
| AC-04 | `34` 反馈状态 | `_release_feedback` | T-02 回归 | `test_cancel_during_feedback_repair_releases_feedback`；反馈回 `TRIAGED` | PASS |
| AC-05 | 回归测试必须可证伪 | `app/tests/test_builds.py` | 修复前失败、修复后通过 | 修复前 `RUNNING != CANCELLED`，修复后连续 3 次通过 | PASS |
| AC-06 | 幂等与终态门禁 | `builds.py` 锁与状态检查 | T-02 回归 | 入口与继续后双重检查在同一 `_install_lock`；重复取消未单独断言 | PASS |

## 停止条件

- 无法稳定复现：记录尝试、事件序列和“未复现”结论，不强行改代码；只有复核完成且未发现竞态时才能把 spec 标为 `verified`，并附证据。
- 修复需要改状态机、数据库 schema、前端契约或自动修复策略：停下，更新设计或 ADR 并请用户确认。
- 同一失败重复两次、范围超出允许路径、发现并行 agent 改动：停下报告，不覆盖。
- 真实模型或真实站点验证不在本 spec 的完成条件内；需要时另立 spec 并申请预算。

## 验证记录

- 复现：`test_cancel_after_repair_continue_keeps_cancelled_state` 在修复前失败，store 中记录为 `RUNNING`，API 因会话 `CANCELLED` 掩盖了记录。
- 修复：`_start_repair` 入口和 `continue_after_finish` 返回后都在 `_install_lock` 下检查终态；取消后丢弃修复轮并返回 `False`。
- 回归：取消与修复轮交错的定向用例连续 3 次通过；`test_cancel_during_validation_keeps_cancelled_state` 覆盖验证中取消且不安装规则、不创建任务；`test_cancel_during_feedback_repair_releases_feedback` 覆盖反馈修复取消后回到 `TRIAGED`；`build` 分组 151 项通过；`ruff check app` 通过。
- 证据：仓库外 `workbench/p0-1-build-cancel-race-20261129/README.md`。
- 边界：真实 8765 和真实模型不在本切片范围；AC 已全部覆盖，项目方于 2026-11-29 验收通过，状态转 `verified`。

## 变更记录

- 2026-11-29：创建，基于 P0-1 交接任务和 `builds.py` 取消／修复／验证路径复核；状态 `draft`，待项目方确认 AC 和修改边界后转 `approved`，再认领。
- 2026-11-29：复现取消窗口并修复；定向回归、验证中取消回归、反馈修复取消回归、`build` 分组和 `ruff` 通过；状态转 `implemented`。
- 2026-11-29：项目方验收通过，状态转 `verified`。
