---
title: 规则全量重写 rebuild
spec_id: SPEC-65
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-29
design_doc: ../65-采集中规则失效与重写链路设计.md
---

# SPEC-65 规则全量重写 rebuild

## 用户结果

已接入站点在采集前后发现当前规则整体不适用时，操作者可以从构建详情发起一次“全量重写规则”，而不只是做定向 `repair`。重写构建产出新的候选版本；激活前旧规则继续服务新运行，激活后旧版本被取代。任务不会自动改绑，操作者确认后再开始新一次采集；旧运行和旧结果继续保留。

本切片解决“规则整体重写并进入候选”的链路，不解决失败候选继续修复、旧会话复用或清空数据复用运行。

## 非目标

- 不允许改变市场和币种；第一切片只做同市场、同币种的重写。需要改市场或币种时另立 spec，并在设计中确认变更项和二次确认。
- 不实现“停止并重写”单流程；取消运行和发起重写仍是两个动作。
- 不实现从失败候选继续修复、旧构建会话复用或新运行自动创建。
- 不改变任务状态机、计数口径、规则版本账本、反馈复跑和候选激活门禁。
- 不提供清空已采数据、复用同一运行的入口。
- 不改共享文件 `docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md`；由协调者统一更新。

## 已确认与假设

- 按[采集中规则失效与重写链路设计](../65-采集中规则失效与重写链路设计.md)和[数据清理、规则变更与结果隔离设计](../55-数据清理与规则变更设计.md)的推荐默认：新规则产生新构建和新版本，激活后另起新运行，旧运行保留。
- 用户以“继续”授权按设计页推荐顺序推进；本 spec 先落 `rebuild`，失败候选继续修复和旧会话复用留到后续。
- `rebuild` 默认沿用同一 `rule_id`、递增 `rule_version`；站点身份变化不在本切片。
- 候选仍由人工激活；初始构建的自动激活策略不套用到 `rebuild`。

## 约束与 Oracle

- `rebuild` 只在站点没有活跃运行、没有活跃构建时可用；站点已有生效规则是允许条件，不是阻断条件。
- 重写构建不能偷偷改市场或币种；请求里出现市场／币种变更时返回明确错误，不静默忽略。
- 旧规则在候选激活前继续生效；激活前新任务仍使用旧版本。
- 验证至少要有候选冒烟和内容审计；不要求同页回归，因为重写可能改变发现源和范围。验证报告必须显式写明回归未执行及原因，不能用空数组冒充已回归。
- 旧构建、旧会话、旧运行和旧结果保留；失败或取消不删除旧规则。
- Oracle 是 API 契约、构建记录、验证报告、前端可观察状态和现有回归测试，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 站点已有生效规则、没有活跃运行和活跃构建时，构建详情提供“全量重写规则…”入口；确认框显示当前规则、会新建构建、候选激活前旧规则继续生效、可能改变发现源和范围、旧运行保留。活跃运行、活跃构建、构建服务不可用时显示禁用原因。 |
| AC-02 | MUST | 构建启动接口接受 `mode=rebuild`，新增 `POST /api/builds/{build_id}/rewrite`；校验站点已接入、规则文件存在、无活跃运行和构建；`request_id` 重复提交返回同一构建；市场或币种变更返回 `409` 和可读原因；失败不创建构建。 |
| AC-03 | MUST | 重写构建记录 `mode=rebuild`，使用新构建和新会话；产出候选版本并登记 `rule_versions`；默认不自动激活；验证报告包含候选冒烟、内容审计和 `regression.mode=none` 及原因。 |
| AC-04 | MUST | 候选激活前，站点生效指针和任务规则不变；激活后旧版本 `superseded`，新版本 `active`；任务不自动改绑，界面提供更新任务和再次采集入口；旧运行仍可查看和导出。 |
| AC-05 | MUST | 重写失败、取消或候选验证不通过时，旧规则、旧运行和已有采集数据保留；不删除旧构建或旧会话；不提供清空复用入口。 |
| AC-06 | MUST | 后端定向与受影响分组测试、`ruff` 通过；前端 lint／typecheck／test／format／build 通过；OpenAPI 快照更新；文档链接和导出检查通过；8765 加载新构建并走查入口、确认框和禁用状态。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 重写构建后端 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/src/ecom_crawler/web/app.py` 的构建请求与端点、`app/tests/test_builds.py`、`app/tests/test_web.py`、`app/schemas/openapi.json` | 任务状态机、规则激活门禁、反馈复跑、其他 API | 无 | `mode=rebuild` 创建、校验、幂等、市场和币种阻断、候选安装与验证报告通过 | `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q`、`api -q`、`ruff` | 仓库外 `workbench/spec-65-rebuild-20261129/` | IMPLEMENTED |
| T-02 构建详情入口 | OpenCode | `app/frontend/src/features/builds/BuildDetailPage.tsx`、`BuildDetailPage.test.tsx`、`app/frontend/src/lib/api.ts` | 其他前端页面、共享组件行为、构建后端 | T-01 | 入口、确认框、禁用原因、调用和跳转新构建通过 | `npm run lint`、`npm run typecheck`、`npm test`、`npm run format:check`、`npm run build` | 同上 | IMPLEMENTED |
| T-03 设计文档同步 | OpenCode | `docs/65-采集中规则失效与重写链路设计.md`、`docs/55-数据清理与规则变更设计.md`、`docs/34-规则修复与异常工作流.md` | `docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` | T-01、T-02 | `rebuild` 状态、入口、验证边界和实施状态一致 | `python scripts/check_docs_links.py`、`python scripts/export_docs.py` | 同上 | IMPLEMENTED |
| T-04 真实入口验证 | OpenCode | 仅证据目录 | 业务代码 | T-01、T-02 | 8765 加载新构建，入口、确认框、禁用状态和候选卡走查通过；无模型调用 | 浏览器走查 + 现有构建记录 | 同上 | IMPLEMENTED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；本 spec 完成后由负责人回报状态、测试计数、8765 入口和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 设计页入口与确认要求 | `BuildDetailPage.tsx` | 前端定向回归 + 8765 走查 | `rewrite-dialog-1280.png`、构建 `build-0b05c9ee8e91` | PASS |
| AC-02 | 构建 API 契约与站点空闲校验 | `web/app.py`、`builds.py` | 后端定向回归 | `test_rewrite_*`、`test_rebuild_mode_starts_from_batch_site_endpoint` | PASS |
| AC-03 | `rebuild` 模式、候选与验证报告 | `builds.py` | 后端构建分组 | `test_rewrite_creates_rebuild_candidate_without_changing_active_rule` | PASS |
| AC-04 | 激活事务与任务绑定边界 | `web/app.py`、`runtime/store.py` | 激活回归 + 后端断言 | 同上激活断言 | PASS |
| AC-05 | 旧规则和旧数据保留 | `builds.py` | 失败回归 | `test_rewrite_failure_keeps_active_rule` | PASS |
| AC-06 | 仓库质量门禁 | 全部改动 | 测试、lint、typecheck、format、build、文档检查 | 命令输出见下节 | PASS |

## 实现与验证

2026-11-29 完成第一切片：

- 后端新增 `mode=rebuild`、`POST /api/builds/{build_id}/rewrite`、`BuildRecord` 的 `rebuild` 模式、重写 brief 和 `regression.mode=none`；市场和币种变更返回 `409`。
- 后端构建分组 155 项、API 分组 182 项通过，`ruff` 通过；OpenAPI 快照已重新生成。
- 前端新增“全量重写规则…”入口、确认框、调用和跳转；全量 295 项测试、lint、typecheck、format、build 通过。
- 8765 已重启并加载新构建；构建 `build-0b05c9ee8e91` 的「更多」菜单显示“全量重写规则…”，确认框显示旧规则继续生效、可能改变发现源和范围、市场和币种不变、不会自动开始采集；未点击确认，未创建新构建或调用模型。截图在仓库外 `workbench/spec-65-rebuild-20261129/rewrite-dialog-1280.png`。
- 文档链接 121 个文件、1708 条通过；示例检查、导出和 ZIP 复核通过（131 个文件）。

未覆盖：真实模型重写、真实站点采集、市场和币种变更、失败候选继续修复、旧会话复用、取消并重写单流程。它们不在本切片完成条件内。

## 停止条件

- 需要改变市场或币种：停下，另立 spec 并请用户确认。
- 需要修改共享文件、任务状态机、激活门禁或反馈复跑：停下报告，不扩范围。
- 同一失败重复两次、并行改动冲突或构建服务不可用：停下报告。
- 需要真实模型调用或真实站点采集：不在本 spec 的完成条件内；需要时另立 spec 并申请预算。

## 变更记录

- 2026-11-29：创建。按设计页推荐顺序，第一切片为同市场、同币种的 `rebuild`；失败候选继续修复、旧会话复用和停止并重写向导留到后续。
- 2026-11-29：用户以“继续”授权按推荐默认推进；spec 转为 `in-progress`。实现期间主仓库并行改动已收口，随后回到主仓库完成。
- 2026-11-29：实现和自动验证完成；spec 状态 `implemented`，等待用户验收。共享文件与验收记录由协调者更新。
- 2026-11-29：用户在 8765 走查 `build-0b05c9ee8e91` 的“全量重写规则…”入口和确认框后验收通过；spec 状态改为 `verified`。共享索引和交接记录仍由协调者更新。
