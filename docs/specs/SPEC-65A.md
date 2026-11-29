---
title: 基于失败候选继续修复
spec_id: SPEC-65A
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-29
design_doc: ../65-采集中规则失效与重写链路设计.md
---

# SPEC-65A 基于失败候选继续修复

## 用户结果

一次修复或重写构建产出了候选规则，但候选验证未通过。操作者可以在构建详情直接“基于本次候选继续修复”，新构建以这个失败候选为起点继续改，而不是从站点生效规则重新开始。旧构建、旧会话、旧候选和旧运行保留；站点生效规则在新候选激活前不变。

本切片解决“接着失败候选改”的入口、血缘和验证基线，不在旧构建上原地修改。

## 非目标

- 不把新指令追加到旧构建会话，也不跨构建复用模型会话；该能力另立 spec（暂记 `SPEC-65B`）并先做可行性验证。
- 不改变站点生效规则、任务绑定、反馈复跑、候选激活门禁或任务状态机。
- 不允许改变市场和币种；市场和币种变更仍走后续切片。
- 不允许编辑已安装候选版本；继续修复必须产生新的不可变版本。
- 不清理旧构建、旧会话、旧候选或旧运行。

## 已确认与假设

- 新构建使用 `mode=repair`，但源规则是失败候选，不是站点生效规则；新构建记录 `parent_build_id` 和 `source_rule_version`。
- 新构建的回归基线仍是站点生效规则，避免用失败候选当“旧规则”掩盖交付退化；候选冒烟和问题样本检查正常执行。
- 新候选仍由人工激活；旧规则在激活前继续服务新运行。
- 第一切片只在构建详情提供入口，不新增独立页面；工作台规则抽屉的入口后置。

## 约束与 Oracle

- 只有构建记录的候选版本存在、文件可读、哈希与 `rule_versions` 一致，且验证状态为 `FAILED` 或 `INCOMPLETE` 时，才允许“基于本次候选继续修复”。
- 候选验证 `PASSED` 时不应继续修复，应激活或放弃；候选已被拒绝、清理或版本文件缺失时返回明确错误。
- 站点有活跃运行或活跃构建时拒绝创建；不自动取消或暂停当前工作。
- 新构建的 `source_rule_version`／`source_rule_sha256` 指向失败候选；`parent_build_id` 指向原构建；`change_summary.parent_version` 是失败候选版本。
- 回归基线固定为请求时站点生效规则；站点生效规则在排队期间变化时，新构建应重新校验或失败，不静默换基线。
- 旧候选和旧构建保留；失败不删除任何历史。
- Oracle 是 API 契约、构建记录、验证报告、前端可观察状态和现有回归测试，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 构建详情在候选验证 `FAILED`／`INCOMPLETE` 时显示“基于本次候选继续修复…”；确认框显示源候选、新构建、回归基线为生效规则、旧构建和旧运行保留。候选 `PASSED`、已拒绝、已清理或文件缺失时隐藏或禁用并说明原因。 |
| AC-02 | MUST | 新增 `POST /api/builds/{build_id}/repair-candidate`，请求带 `request_id`；校验候选版本和哈希、站点无活跃运行和构建、候选与站点同一 `rule_id`；重复请求返回同一新构建；失败不创建构建。 |
| AC-03 | MUST | 新构建记录 `mode=repair`、`parent_build_id` 指向原构建、`source_rule_version` 和哈希指向失败候选；修复 brief 以候选规则为 `existing-rule.yaml`；`change_summary.parent_version` 为候选版本。 |
| AC-04 | MUST | 新构建的回归基线是请求时站点生效规则，不是失败候选；候选冒烟和问题样本检查正常执行；验证报告记录基线版本和哈希；新候选仍人工激活。 |
| AC-05 | MUST | 激活前站点生效规则和任务绑定不变；激活后旧版本 `superseded`；旧构建、旧会话、旧候选和旧运行保留；不提供清空复用入口。 |
| AC-06 | MUST | 后端受影响分组、`ruff`、前端 lint／typecheck／test／format／build、OpenAPI 快照、文档链接和导出通过；8765 加载新构建并走查入口、确认框和禁用状态；不调用真实模型。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 候选继续修复后端 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/src/ecom_crawler/web/app.py`、`app/src/ecom_crawler/runtime/models.py`、`app/src/ecom_crawler/runtime/store.py` 的构建字段与迁移、`app/tests/test_builds.py`、`app/tests/test_web.py`、`app/schemas/openapi.json` | 任务状态机、激活门禁、反馈复跑、其他 API | 无 | 入口校验、候选基线和回归基线分离、血缘字段、幂等和失败边界通过 | `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q`、`api -q`、`ruff` | 仓库外 `workbench/spec-65a-candidate-repair-20261129/` | IMPLEMENTED |
| T-02 构建详情入口 | OpenCode | `app/frontend/src/features/builds/BuildDetailPage.tsx`、`BuildDetailPage.test.tsx`、`app/frontend/src/lib/api.ts` | 其他前端页面、共享组件行为、构建后端 | T-01 | 入口、确认框、候选状态和禁用原因通过 | `npm run lint`、`npm run typecheck`、`npm test`、`npm run format:check`、`npm run build` | 同上 | IMPLEMENTED |
| T-03 设计文档同步 | OpenCode | `docs/65-采集中规则失效与重写链路设计.md`、`docs/55-数据清理与规则变更设计.md`、`docs/34-规则修复与异常工作流.md` | `docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` | T-01、T-02 | 入口、血缘、验证基线和未实现边界一致 | `python scripts/check_docs_links.py`、`python scripts/export_docs.py` | 同上 | IMPLEMENTED |
| T-04 真实入口验证 | OpenCode | 仅证据目录 | 业务代码 | T-01、T-02 | 8765 走查入口、确认框和候选状态；不调用模型 | 浏览器走查 + 现有构建记录 | 同上 | IMPLEMENTED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；本 spec 完成后由负责人回报状态、测试计数、8765 入口和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 设计页候选继续修复入口 | `BuildDetailPage.tsx` | 前端定向回归 + 8765 走查 | `candidate-repair-dialog-1280.png`、构建 `build-0b05c9ee8e91` | PASS |
| AC-02 | 候选与站点空闲校验 | `web/app.py`、`builds.py` | 后端定向回归 | `test_repair_candidate_*` | PASS |
| AC-03 | 候选基线、血缘与 brief | `builds.py`、`runtime/models.py`、`runtime/store.py` | 后端构建分组 | `test_repair_candidate_uses_failed_candidate_and_active_baseline` | PASS |
| AC-04 | 回归基线为生效规则 | `builds.py` | 验证报告断言 | 同上回归断言 | PASS |
| AC-05 | 激活前指针不变、历史保留 | `store.py`、激活回归 | 激活断言 + 失败回归 | 同上站点生效版本断言 | PASS |
| AC-06 | 仓库质量门禁 | 全部改动 | 测试、lint、typecheck、format、build、文档检查 | 命令输出见下节 | PASS |

## 待确认决策

- `parent_build_id` 是新增 `builds` 列，还是只存 `request_json`；建议新增列，便于构建列表和血缘查询。
- 回归基线在排队期间发生变化时，是重新读取生效规则并继续，还是让构建失败；建议失败并提示重新发起，避免静默换基线。
- 候选验证 `INCOMPLETE` 是否允许继续修复；建议允许，因为它仍是有价值的基线，但需要显示缺口。
- 旧会话复用是否在本切片内尝试；建议排除，另立 `SPEC-65B` 先验证跨构建复用会话的可行性和证据边界。

## 实现与验证

2026-11-29 完成第一切片：

- 新增 `builds.parent_build_id` 列和 `BuildRecord.parent_build_id`，构建详情返回该字段；旧账本通过增量迁移补列。
- 新增 `POST /api/builds/{build_id}/repair-candidate`；新构建 `mode=repair`，`source_rule_version` 指向失败候选，`parent_build_id` 指向原构建，回归基线记录为请求时站点生效规则。
- 修复 brief 以候选规则为 `existing-rule.yaml`；`change_summary.parent_version` 为候选版本；验证回归使用生效规则，候选冒烟和问题样本检查正常执行。
- 构建详情新增“候选未通过，可以继续修复”区和“基于本次候选继续修复…”按钮；确认框说明新构建、回归基线、旧记录保留和模型费用。
- 后端构建分组 157 项、API 分组 182 项、`ruff` 通过；前端 296 项、lint、typecheck、format、build 通过；OpenAPI 快照已更新。
- 8765 已重启并加载新构建；构建 `build-0b05c9ee8e91` 显示入口和确认框，未点击确认，未创建构建或调用模型。截图在仓库外 `workbench/spec-65a-candidate-repair-20261129/candidate-repair-dialog-1280.png`。
- 文档链接 122 个文件、1716 条通过；示例检查、导出和 ZIP 复核通过。

未覆盖：跨构建复用旧模型会话（`SPEC-65B`）、真实模型调用、真实站点采集、市场和币种变更、取消并重写单流程。

## 停止条件

- 需要跨构建复用旧模型会话：停下，另立 spec 和可行性实验。
- 需要改变市场或币种、站点身份或规则 `rule_id`：停下报告。
- 需要修改共享文件、激活门禁、反馈复跑或任务状态机：停下报告，不扩范围。
- 同一失败重复两次、并行改动冲突或构建服务不可用：停下报告。
- 需要真实模型调用或真实站点采集：不在本 spec 的完成条件内；需要时另立 spec 并申请预算。

## 变更记录

- 2026-11-29：创建。按设计页 P2-5 先起草“基于失败候选继续修复”；旧会话复用暂列 `SPEC-65B`，市场／币种变更另立切片。
- 2026-11-29：用户确认推荐默认；实现和自动验证完成；spec 状态 `implemented`，等待用户验收。共享文件与验收记录由协调者更新。
- 2026-11-29：用户在 8765 走查 `build-0b05c9ee8e91` 的候选继续修复入口和确认框后验收通过；spec 状态改为 `verified`。
