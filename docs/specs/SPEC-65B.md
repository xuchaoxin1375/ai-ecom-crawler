---
title: 旧构建上下文回放
spec_id: SPEC-65B
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-29
design_doc: ../65-采集中规则失效与重写链路设计.md
---

# SPEC-65B 旧构建上下文回放

## 用户结果

基于失败候选继续修复时，新构建会把上次构建的候选规则、验证结论、失败原因和脱敏后的构建摘要放进自己的 `input/previous-build/`，让 Agent 在独立工作区里接着参考，而不是只从候选规则文件重新开始。旧构建、旧会话和旧工作区不被修改；新构建仍是独立记录和独立证据。

本切片只做**上下文回放**，不把新指令追加到旧模型会话。T-00 已确认 OpenCode 支持 fork，但 `move` 需要一次真实模型轮次才能确认目录切换；fork/move 另立 `SPEC-65C`。

## 非目标

- 不共享旧工作区，不让新构建直接读写旧构建目录。
- 不原地修改旧构建、旧会话、旧候选或旧运行。
- 不实现跨构建复用旧模型会话（fork/move）；该能力另立 `SPEC-65C`，先做一次真实模型轮次。
- 不把旧 trace 中的密钥、Cookie、代理凭据、整页原文或无关任务输出带进新工作区。
- 不改变候选继续修复的来源规则、回归基线、激活门禁和任务状态机。
- 不在回放实现或验证中调用真实模型；需要模型预算时另立授权。
- 不实现市场和币种变更、取消并重写单流程。

## 可行性问题

| 问题 | 需要确认 | 失败时的回退 |
| --- | --- | --- |
| 会话目录绑定 | OpenCode 的 session 是否固定绑定创建时的 `directory`；能否为同一会话切换目录 | 不共享目录；改用新工作区回放上下文 |
| 会话 fork | `POST /api/session` 或等价接口是否支持从旧会话创建 fork／子会话 | 不支持 fork 时只做回放 |
| prompt 目录覆盖 | `POST /api/session/{id}/prompt` 是否接受 `location.directory` 或其他目录覆盖 | 不接受时不跨目录复用 |
| 权限与工具 | fork 后的会话是否继承权限、模型、MCP 和工具限制 | 继承不可控时不使用 fork |
| 读取旧会话 | 能否只读导出旧会话消息／trace，并限制大小和脱敏 | 不能只读时不读取 |
| 旧会话可用性 | 服务重启、会话清理或 build 历史是否仍能取到会话 | 会话不可用时回退到回放或提示重新构建 |

决策标准：只有 fork 能保证“新工作区、旧会话上下文、旧构建只读”三个条件同时成立时才采用；否则第一切片只做回放。

## T-00 可行性结论（2026-11-29）

环境：本机 OpenCode `2.4.2`，临时 `opencode serve`，未调用真实模型。证据在仓库外 `workbench/spec-65b-session-reuse-20261129/`，报告为 `T-00-report.md`，原始探测为 `probe*.json`。

| 能力 | 结论 |
| --- | --- |
| 目录绑定 | `POST /api/session` 用 `location.directory` 决定初始目录；`GET` 返回 `location.directory` |
| `parentID` 创建子会话 | 可用，但子会话仍在父会话目录；`parent_id` 和未知 `fork` 字段被忽略 |
| fork | `POST /api/session/{id}/fork` 可用；空会话拒绝；有历史时复制历史并记录 `fork.sessionID`／`fork.boundary` |
| move | `POST /api/session/{id}/move` 返回 `204`，并在 inbox 写入 `type=move` 项目标目录；`GET` 的当前目录在投递前仍是旧目录 |
| 只读导出 | `GET /api/session/{id}/message` 和 `/api/experimental/session/{id}/export` 可只读读取 |
| 无模型写入 | `prompt` 的 `resume=false` 只写 inbox，不启动模型；不能替代真实历史 |
| 历史导入 | `POST /api/experimental/session/import` 可导入带历史的消息，已验证 fork 复制历史 |

结论：**fork + move 在 API 层面可行**，但 `move` 是投递队列项，需要一次真实模型轮次确认目录切换和 `location-switched` 证据；`move` 之前不能声称新目录已生效。本切片只采用回放；fork/move 的模型验证和实现另立 `SPEC-65C`。

## 已确认与假设

- 新构建仍以失败候选为源，`source_rule_version`、`parent_build_id`、回归基线与 `SPEC-65A` 一致。
- 上下文延续只影响构建期 Agent 的提示和输入，不进入运行期规则包，也不改变任务结果口径。
- 旧构建的消息、trace、验证和规则文件可以只读读取；旧工作区只读取候选规则、构建笔记和验证摘要，其他内容默认不复制。
- 本切片 `context_mode` 只允许 `none` 或 `replay`；`fork` 不提供，留给 `SPEC-65C`。

## 约束与 Oracle

- 新构建必须有独立 `build_id` 和独立工作区；旧工作区不被写入。
- 回放内容必须有明确来源、截断上限和脱敏规则；缺失时说明缺口，不用空内容冒充完整上下文。
- 回放模式不创建或追加旧会话，只读旧构建的规则、验证和笔记；新构建使用自己的新会话和独立工作区。
- 旧构建不可用、会话过期或回放内容超限时，界面说明原因并允许改用普通候选继续修复。
- Oracle 是 OpenCode API 行为、构建记录、工作区文件清单、前端可观察状态和回归测试，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 候选继续修复确认框说明会沿用上次构建的规则、验证结论和脱敏摘要；说明新构建、旧构建只读、上下文来源和可能缺失的内容。 |
| AC-02 | MUST | 新构建记录 `parent_build_id`、`context_source_build_id` 和 `context_mode=replay`；旧构建、旧会话和旧工作区不变。 |
| AC-03 | MUST | 回放模式在新工作区生成 `input/previous-build/`，至少包含候选规则、验证结论、变更摘要、构建笔记和 `summary.md`；不得包含密钥、Cookie、代理凭据或整页原文。 |
| AC-04 | MUST | `context_mode=fork` 不可用；本切片只提供 `none`／`replay`，旧会话不被追加。 |
| AC-05 | MUST | 上下文延续不改变候选来源、回归基线、激活门禁和旧运行保留；新候选仍人工激活。 |
| AC-06 | MUST | 旧构建不存在、候选规则缺失、上下文为空或超限时返回明确错误或回退提示，不创建不完整的“已沿用上下文”记录。 |
| AC-07 | MUST | 后端受影响分组、`ruff`、前端 lint／typecheck／test／format／build、OpenAPI 快照、文档链接和导出通过；8765 走查入口和确认框；可行性实验不调用真实模型。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-00 会话复用可行性 | OpenCode | 仓库外证据目录；必要时 `experiments/build-agent/` 的只读探针脚本 | 业务代码、共享规则、真实模型 | 无 | 记录 session 目录绑定、fork、move、权限继承和只读导出结论；目录切换待一次模型轮次 | 本地 OpenCode API 探针 + 文档核对 | 仓库外 `workbench/spec-65b-session-reuse-20261129/` | IMPLEMENTED |
| T-01 上下文回放后端 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/src/ecom_crawler/web/app.py`、`app/tests/test_builds.py`、`app/tests/test_web.py`、`app/schemas/openapi.json` | 任务状态机、激活门禁、旧构建写入 | T-00 | 回放文件、截断、脱敏、构建字段和失败回退通过 | `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q`、`api -q`、`ruff` | 同上 | IMPLEMENTED |
| T-03 构建详情入口 | OpenCode | `app/frontend/src/features/builds/BuildDetailPage.tsx`、`BuildDetailPage.test.tsx`、`app/frontend/src/lib/api.ts` | 其他前端页面、共享组件行为 | T-01 | 选项、确认框、回退和禁用原因通过 | lint／typecheck／test／format／build | 同上 | IMPLEMENTED |
| T-04 设计文档同步 | OpenCode | `docs/65-采集中规则失效与重写链路设计.md`、`docs/34-规则修复与异常工作流.md` | 共享文件 | T-01、T-03 | fork／回放状态、边界和未实现项一致 | 文档链接与导出 | 同上 | IMPLEMENTED |
| T-05 真实入口验证 | OpenCode | 仅证据目录 | 业务代码 | T-01、T-03 | 8765 走查入口、确认框和回退；不调用模型 | 浏览器走查 | 同上 | IMPLEMENTED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；本 spec 完成后由负责人回报状态、测试计数、8765 入口和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 设计页上下文回放入口 | `BuildDetailPage.tsx` | 前端定向回归 + 8765 | `replay-dialog-1280.png`、构建 `build-0b05c9ee8e91` | PASS |
| AC-02 | 新构建血缘与模式字段 | `builds.py`、`web/app.py` | 后端构建分组 | `test_repair_candidate_uses_failed_candidate_and_active_baseline` | PASS |
| AC-03 | 回放文件、截断与脱敏 | `builds.py` | 工作区文件与脱敏断言 | 同上 `previous-build` 断言 | PASS |
| AC-04 | 不提供 fork；只允许 replay／none | `web/app.py` | 请求模型与后端校验 | `BuildRepairCandidateRequest.context_mode` | PASS |
| AC-05 | 候选、基线和激活不变 | `builds.py`、`web/app.py` | 激活回归 | 同上站点生效版本断言 | PASS |
| AC-06 | 候选缺失与回放超限处理 | `web/app.py`、`builds.py` | 失败边界回归 | 同上候选文件缺失断言 | PASS |
| AC-07 | 仓库质量门禁 | 全部改动 | 测试、lint、typecheck、format、build、文档检查 | 命令输出见下节 | PASS |

## 待确认决策

- 第一切片只做回放已确认；fork/move 的目录切换需要一次真实模型轮次，另立 `SPEC-65C`，不把目录绑定问题带进主路径。
- 回放摘要的人物、工具调用和思考片段保留到什么粒度；建议只保留结论、失败分类、样本和关键工具结果，不复制完整思考。
- 回放内容上限和脱敏规则；建议按字节和条数双上限，复用构建 trace 的脱敏边界。
- 旧会话不可用时是否自动回退到普通候选继续修复；建议提示后由用户选择，不静默降级。

## 实现与验证

2026-11-29 完成回放第一切片：

- `POST /api/builds/{build_id}/repair-candidate` 默认 `context_mode=replay`；新构建记录 `parent_build_id`、`context_source_build_id` 和 `context_mode`。
- 新工作区生成 `input/previous-build/`：候选规则、`validation.json`、`change-summary.json`、`build-notes.md`、`summary.md` 和 `context.json`；单文件 16KB、总量 64KB 上限，密钥／Cookie／代理凭据脱敏。
- 修复 brief 提示读取 `previous-build/summary.md`，并说明这是主机回放、不是旧会话；新构建仍使用独立工作区和独立会话。
- 构建详情确认框说明“会沿用上次构建的规则、验证结论和脱敏摘要”，并保留旧规则激活前继续生效、旧记录保留和模型费用提示。
- 后端构建分组 157 项、API 分组 182 项、`ruff` 通过；前端 296 项、lint、typecheck、format、build 通过；OpenAPI 快照更新。
- 8765 已重启并加载新构建；构建 `build-0b05c9ee8e91` 显示回放确认框，未点击确认，未创建构建或调用模型。截图在仓库外 `workbench/spec-65b-session-reuse-20261129/replay-dialog-1280.png`。
- 文档链接 123 个文件、1721 条通过；示例检查、导出和 ZIP 复核通过。

未覆盖：跨构建复用旧模型会话（fork/move，`SPEC-65C`）、真实模型回放效果、真实站点采集、市场和币种变更、取消并重写单流程。

## 停止条件

- fork/move 需要一次真实模型轮次：另立 `SPEC-65C` 和预算，不在本切片内执行。
- 需要修改 OpenCode 上游、共享旧工作区、读取未脱敏内容或接触凭据：停下报告。
- 需要真实模型调用：另立预算和授权。
- 需要修改共享文件、激活门禁、反馈复跑或任务状态机：停下报告。
- 同一失败重复两次、并行改动冲突或构建服务不可用：停下报告。

## 变更记录

- 2026-11-29：创建。先做会话目录绑定和 fork 可行性；默认只做有界、脱敏的上下文回放，不共享旧工作区。
- 2026-11-29：T-00 完成。OpenCode `2.4.2` 支持 fork；`move` 是投递队列项，需一次真实模型轮次确认目录切换。旧会话只读、历史复制和导出可用，未调用模型。
- 2026-11-29：用户选择先实现回放；回放后端、构建详情入口和验证完成。spec 状态 `implemented`，等待验收；fork/move 留给 `SPEC-65C`。
- 2026-11-29：用户在 8765 走查 `build-0b05c9ee8e91` 的回放确认框后验收通过；spec 状态改为 `verified`。
