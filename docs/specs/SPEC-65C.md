---
title: fork/move 旧会话复用
spec_id: SPEC-65C
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-29
design_doc: ../65-采集中规则失效与重写链路设计.md
---

# SPEC-65C fork/move 旧会话复用

## 用户结果

基于失败候选继续修复时，操作者可以选择“沿用旧模型会话”，让新构建在独立工作区里继续旧构建的模型会话上下文，而不是只读取回放文件。旧构建、旧会话和旧工作区不被追加；新构建有独立 `build_id`、独立工作区和独立验证证据。

本切片建立在 `SPEC-65A`（候选继续修复）和 `SPEC-65B`（上下文回放）之上，只增加 `context_mode=fork`，不改变候选来源、回归基线和激活门禁。

## 非目标

- 不在本 spec 的实现路径内直接调用真实模型；T-00b 的受控实验已完成，正式构建需使用可用模型。
- 不共享旧工作区，不让旧会话继续写旧构建目录。
- 不原地修改旧构建、旧会话、旧候选或旧运行。
- 不改变候选继续修复的来源规则、回归基线、激活门禁和任务状态机。
- 不实现市场／币种变更、取消并重写单流程或自动激活。
- 不在 fork 目录切换未确认时把 `context_mode=fork` 暴露为可用。

## 前置结论（T-00）

T-00 已确认 OpenCode `2.4.2`：

- `POST /api/session/{id}/fork` 可创建带历史的子会话；空会话拒绝。
- `POST /api/session/{id}/move` 返回 `204`，在 inbox 写入 `type=move` 项目标目录；当前 `location.directory` 在投递前仍是旧目录。
- `GET /api/session/{id}/message` 和 `/api/experimental/session/{id}/export` 可只读读取。
- 旧会话只读、历史复制和导出已验证；`move` 的目录切换和 `location-switched` 还需一次真实模型轮次。

证据在仓库外 `workbench/spec-65b-session-reuse-20261129/`。

## T-00b 模型轮次实验

在 `context_mode=fork` 可进入生产路径前，先做一次受控实验：

- 使用临时 `opencode serve` 和临时目录，不接触正式账本或站点数据。
- 创建一个带一条合成历史的源会话，fork 到子会话，move 到新的 `build-b/work`。
- 用当前测试模型发一条短指令（例如“Reply OK; do not use tools”），只在临时会话内执行，禁止工具和网络。
- 记录 `location-switched` 消息、当前 `location.directory`、inbox 投递、token／费用和会话历史；确认新工作区确实是执行目录。
- 失败、目录未切换或费用不可接受时，停止 fork 方案，保留回放。

T-00b 需要一次模型调用授权；未授权前 spec 保持 `draft`，不实现 T-01。

## T-00b 结果（2026-11-29）

已使用一次免费模型 `opencode/seaglass-alpha-free` 和全 deny 权限完成受控尝试。结果：

- fork 从 `build-a/work` 创建，`move` 在 inbox 写入 `build-b/work`。
- 发送正式 prompt 后，会话出现 `location-switched`：从 `build-a/work` 切到 `build-b/work`；`GET /api/session/{id}` 的当前目录变为 `build-b/work`，系统说明从 `build-b/work/AGENTS.md` 读取。
- 模型调用被供应商以 `provider.free-limit` 429 拒绝，`cost=0`、`tokens=0`，没有工具调用；没有重试或切换模型。
- 旧会话仍在 `build-a/work`，未被追加。

结论：`fork + move + prompt` 的目录切换机制已确认；免费模型额度不可用是供应商限制，不等于目录切换失败。正式构建仍需使用当前可用的付费／订阅模型。证据在仓库外 `workbench/spec-65c-fork-20261129/T-00b.json` 和 `T-00b-report.md`。

## 已确认与假设

- 新构建仍以失败候选为源，`parent_build_id`、回归基线与 `SPEC-65A` 一致。
- `context_mode=fork` 只对候选继续修复开放，不用于普通修复或新建构建。
- 源构建必须有可读 `session_id` 和工作区；空会话由 fork API 拒绝，构建失败并提示改用回放，不静默降级。
- fork 继承旧会话的历史，但新工作区、权限、模型和工具边界必须可核对；不可核对时不启用。
- 旧会话只读，fork 后旧会话不追加新消息。

## 约束与 Oracle

- 新构建必须有独立 `build_id` 和独立工作区；旧工作区不被写入。
- fork 只读旧会话；新输出只写 fork 会话和新工作区。
- `move` 必须在发送正式修复 prompt 前完成投递；未看到目标目录或 `location-switched` 时停止，不让模型在旧目录工作。
- 权限和工具必须按新构建的 `default_permissions` 收紧；fork 继承的旧权限不能放宽。
- 回放文件、脱敏和大小上限继续按 `SPEC-65B`；fork 模式不复制旧工作区原文。
- Oracle 是 OpenCode API、构建记录、工作区文件、事件流、验证证据和回归测试，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | T-00b 未通过或未授权时，`context_mode=fork` 不可用；构建详情只显示回放或普通候选继续修复，API 返回明确错误。T-00b 已确认目录切换，可进入实现；正式模型仍需可用。 |
| AC-02 | MUST | T-00b 通过后，`POST /api/builds/{build_id}/repair-candidate` 接受 `context_mode=fork`；要求源构建有可读会话和工作区；空历史由 fork API 拒绝；新构建记录 `parent_build_id`、`context_source_build_id`、`context_mode=fork` 和 fork 会话来源。 |
| AC-03 | MUST | 主机创建 fork、把 move 投递到新工作区，并在发送正式 prompt 前确认 `location-switched` 或等价证据；未确认时构建失败，不写旧工作区。 |
| AC-04 | MUST | 新构建使用 fork 会话和新工作区；旧构建、旧会话和旧工作区不被追加；旧运行和候选保留。 |
| AC-05 | MUST | 新构建的权限、模型和工具按新任务配置收紧；fork 继承的旧权限不能放宽；提示明确新工作区和旧会话只读。 |
| AC-06 | MUST | 源构建无会话、空历史、会话过期、fork 失败、move 未确认或权限不可控时返回明确错误或回退提示，不静默降级。 |
| AC-07 | MUST | 后端受影响分组、`ruff`、前端 lint／typecheck／test／format／build、OpenAPI 快照、文档链接和导出通过；8765 走查入口和确认框；T-00b 费用和证据记录。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-00b 模型轮次实验 | OpenCode | 仓库外证据目录；临时 OpenCode server 和临时工作区 | 正式账本、业务代码、真实站点、工具网络 | T-00 | move 后目录切换、`location-switched`、token／费用记录 | 一次受控模型调用（429，目录切换已确认） | 仓库外 `workbench/spec-65c-fork-20261129/` | IMPLEMENTED |
| T-01 Harness fork/move | OpenCode | `app/src/ecom_crawler/harness/opencode.py`、`adapter.py`、`service.py`、对应测试 | 旧会话追加、旧工作区写入、其他构建路径 | T-00b | fork 创建、move 投递、新目录会话和权限收敛通过 | `test_harness`、定向回归 | 同上 | IMPLEMENTED |
| T-02 后端候选 fork | OpenCode | `app/src/ecom_crawler/builds.py`、`web/app.py`、`tests/test_builds.py`、`app/schemas/openapi.json` | 任务状态机、激活门禁、回放路径 | T-01 | `context_mode=fork`、血缘、回退和失败边界通过 | `build -q`、`api -q`、`ruff` | 同上 | IMPLEMENTED |
| T-03 构建详情入口 | OpenCode | `BuildDetailPage.tsx`、`BuildDetailPage.test.tsx`、`app/frontend/src/lib/api.ts` | 其他前端页面、共享组件行为 | T-02 | fork 选项、确认框、不可用原因和回退通过 | lint／typecheck／test／format／build | 同上 | IMPLEMENTED |
| T-04 设计文档同步 | OpenCode | `docs/65-采集中规则失效与重写链路设计.md`、`docs/34-规则修复与异常工作流.md`、`docs/55-数据清理与规则变更设计.md` | 共享文件 | T-02、T-03 | fork／回放／未实现边界一致 | 文档链接与导出 | 同上 | IMPLEMENTED |
| T-05 真实入口验证 | OpenCode | 仅证据目录 | 业务代码、真实模型 | T-02、T-03 | 8765 走查入口、确认框和回退；不调用模型 | 浏览器走查 | 同上 | IMPLEMENTED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；本 spec 完成后由负责人回报状态、测试计数、8765 入口和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | T-00b 门禁与不可用提示 | `web/app.py`、`BuildDetailPage.tsx` | 门禁回归 + 8765 | 前端禁用无会话入口并提示改用回放；后端返回 `409 BUILD_SESSION_UNAVAILABLE`；8765 确认框走查 | PASS |
| AC-02 | fork 血缘与请求字段 | `builds.py`、`web/app.py` | 后端构建分组 | `test_repair_candidate_uses_failed_candidate_and_active_baseline` | PASS |
| AC-03 | move 投递与目录确认 | `harness/`、`builds.py` | T-00b `location-switched` + 定向回归 | `T-00b.json`、`test_adapter_starts_build_from_fork` | PASS |
| AC-04 | 独立工作区与旧会话只读 | `harness/`、`builds.py` | 工作区／会话断言 | 同上 fork 工作区无 previous-build | PASS |
| AC-05 | 权限、模型和工具收敛 | `harness/` | 权限回归 | `test_adapter_starts_build_from_fork` | PASS |
| AC-06 | 会话不可用与回退 | `web/app.py`、`builds.py` | 失败边界回归 | 后端 `BUILD_SESSION_UNAVAILABLE` 409；前端禁用并提示；未自动降级 | PASS |
| AC-07 | 仓库质量门禁 | 全部改动 | 测试、lint、typecheck、format、build、文档检查 | 后端 build／api、harness、前端 297 项、`ruff`、文档检查；用户 8765 验收 | PASS |

## 实现与验证（T-01～T-05）

2026-11-29 完成 harness、后端和构建详情入口：

- `OpenCodeClient` 增加 `fork_session`、`move_session`、`update_session` 和 `inbox`。
- `OpenCodeHttpAdapter.start_build_from_fork` 创建新工作区、fork 旧会话、把 move 投递到新工作区、检查 inbox 的 move 项，按当前模型池切换模型，并按新任务权限收紧；失败时删除 fork 并标记工作区失败。
- `BuildService.start_build_from_fork` 复用现有的会话、事件泵和依赖桥注册。
- `POST /api/builds/{build_id}/repair-candidate` 接受 `context_mode=fork`；源构建没有会话或工作区时返回 `409 BUILD_SESSION_UNAVAILABLE`；新构建记录 `context_source_session_id` 并调用 fork 路径。
- 候选继续修复测试覆盖 replay 与 fork 两条路径；`FakeBuildAdapter` 记录 fork 来源，harness 测试覆盖 fork、move、inbox 校验、模型切换和权限 PATCH；源会话缺失返回 409 有回归。
- 构建详情在候选未通过时并列提供“基于本次候选继续修复…”（回放）和“沿用旧模型会话…”（fork）；fork 入口在源构建缺少会话或工作区时禁用并显示原因，确认框说明会创建 fork、移动到新工作区并产生模型费用。
- 后端构建分组 158 项、API 分组 182 项、harness 13 项、前端 297 项、`ruff`、前端 lint／typecheck／format／build 通过；OpenAPI 快照更新。
- 8765 已重启加载新后端和前端构建；`build-0b05c9ee8e91` 详情显示两个入口，fork 确认框可打开，未点击“沿用旧会话”以免产生真实模型调用。
- 未调用真实模型；T-00b 的免费模型 429 只影响模型内容，目录切换已确认。2026-11-29 用户已在 8765 走查构建详情入口和确认框，验收通过，spec 状态改为 `verified`。

## 已确认决策

- fork 默认关闭，只对候选继续修复显式开放；默认路径仍是回放。
- 新构建沿用候选来源、`parent_build_id` 和回归基线；模型按当前模型池重选。
- move 未确认时构建失败并清理 fork，不静默降级或让模型在旧目录工作。
- 旧对话、旧工作区和旧构建保留，不删除、不自动归档；会话保留期限留待后续运维策略。

## 停止条件

- T-00b 未获预算、目录未切换或 `location-switched` 不出现：停止 fork，保留回放。
- fork 继承的权限无法收紧，或必须共享旧工作区：停止。
- 需要读取旧工作区未脱敏内容、凭据或整页原文：停止报告。
- 需要修改共享文件、激活门禁、反馈复跑或任务状态机：停下报告。
- 同一失败重复两次、并行改动冲突或构建服务不可用：停下报告。

## 变更记录

- 2026-11-29：创建。基于 T-00 结论，先做 T-00b 一次模型轮次确认 move 后的目录切换；未授权前保持 draft，不实现 fork。
- 2026-11-29：T-00b 完成。免费模型返回 429，但 `location-switched` 和新目录 `build-b/work` 已确认；目录切换机制通过。待确认是否进入 T-01/T-02 实现。
- 2026-11-29：用户确认进入 T-01/T-02；harness fork/move 和后端 `context_mode=fork` 实现完成，构建 158 项、API 182 项、harness 13 项通过。
- 2026-11-29：T-03～T-05 完成。构建详情增加 fork 入口、确认框和不可用原因；前端 297 项、lint／typecheck／format／build 通过；8765 走查入口和确认框。spec 改为 `implemented`，待用户验收后改为 `verified`。
- 2026-11-29：用户验收通过，spec 改为 `verified`；证据在仓库外 `workbench/spec-65c-fork-20261129/`。
