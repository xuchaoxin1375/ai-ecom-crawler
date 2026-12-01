---
title: 构建预算与会话延续
spec_id: SPEC-78
document_type: spec
status: verified
owner: OpenCode
updated: 2026-12-01
design_doc: ../78-构建预算与会话延续设计.md
---

# SPEC-78 构建预算与会话延续

## 目标

预算超时不再删除构建会话；继续原会话时追加新的预算段；新构建默认预算为 1200 秒，并为后续降到 900 秒留下可核验条件。

## 非目标

- 不自动续跑，不自动扩大模型费用。
- 不改变显式取消删除会话的语义。
- 不跨机器迁移会话，不把对话正文写入任务账本。
- 不改变主机验证的 browser／stealth 验证预算。

## 验收条件

- AC-01：预算超时（初始回合、总墙钟、token）走 `detach`，构建记录为 `FAILED`／`error_class=budget`，错误信息提示会话已保留；会话 ID 和工作区仍在。
- AC-02：预算超时后 `continue_session()` 可继续同一构建，`request.max_seconds` 和 `request.max_total_seconds` 至少提升到 1200 并持久化；原有更大的预算不被缩短。
- AC-03：重启后 `adopt_build()` 能接管预算超时保留的会话并继续；会话缺失时仍返回不可用，不伪造。
- AC-04：新建、修复、接入的默认预算为 1200 秒；前端“重新构建”和“全量重写”请求体带 1200；显式 API 预算（如 120 秒）仍按调用方值执行。
- AC-05：前端继续卡说明“追加至少 1200 秒预算”；重做／全量重写说明当前默认 1200 秒。
- AC-06：后端 `build`／`api`、`ruff`、前端测试、lint／typecheck／format／build、文档链接与导出复核通过；设计文档记录降到 900 秒的触发条件。

## 任务与边界

| 任务 | 内容 | 负责人 | 允许修改 |
| --- | --- | --- | --- |
| T-01 | 预算超时改 detach，错误提示和测试 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/tests/test_builds.py` |
| T-02 | 继续会话预算提升和持久化 | OpenCode | `builds.py`、`test_builds.py` |
| T-03 | 默认预算 1200、重做／重写预算参数 | OpenCode | `web/app.py`、`lib/api.ts`、`BuildDetailPage.tsx`、对应测试 |
| T-04 | 设计、spec、ADR 0015 修订、交接和文档 | OpenCode | `docs/78`、本 spec、`docs/adr/0015`、`docs/37`、`docs/45`、`docs/15`、`docs/README.md`、`docs/specs/README.md` |

## 验证

```powershell
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q
cd app/frontend
npm run lint
npm run typecheck
npm test
npm run format:check
npm run build
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

## 证据

- 后端 `build` 166 项、`api` 249 项和 `ruff` 通过；新增 `test_budget_timeout_preserves_session_and_continue_extends_budget`，预算超时三项用例改为断言 `detach` 且不进入显式取消。
- 前端 372 项、lint／typecheck／format／build 通过；`BuildDetailPage.test.tsx` 断言重做请求体带 `max_seconds=1200`、`max_total_seconds=1200`。
- 真实预算超时构建 `build-fa7fddf9bd4a` 的会话在修复前已被旧代码删除，不能追溯恢复；修复后用测试和下一次真实构建验证。
- 8765 已重启加载新后端和新构建：`/api/builds/config` 默认预算 1200 秒；构建详情继续卡显示“继续会追加当前默认预算（至少 1200 秒）”，重做确认框显示“当前默认 1200 秒预算”。未创建运行或构建。
- 文档：链接 158 个文件／2008 条、示例检查和导出复核通过。
- 截图在仓库外 `workbench/spec-78-budget-session-20261201/spec78-budget-continue-1280.png`。
- 设计见[构建预算与会话延续设计](../78-构建预算与会话延续设计.md)。

## 变更记录

- 2026-12-01：预算超时改为 detach，继续会话追加至少 1200 秒；默认预算 1200 秒，重做／全量重写显式带 1200；后端、前端、8765 走查和文档检查通过。项目方验收通过，状态改为 `verified`。`build-fa7fddf9bd4a` 的旧会话在修复前已被删除，不复原；新构建视觉证据仍按 SPEC-76 后续跟踪。

## 停止条件

- 需要改变显式取消语义、自动续跑或跨机器迁移：停下报告。
- 需要扩大 token 预算或新增模型费用控制：另立参数设计。
- 同一失败重复两次、并行改动冲突或范围扩大：停下报告。
