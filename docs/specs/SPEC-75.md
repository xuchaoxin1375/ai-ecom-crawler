---
title: 新站任务创建与 Agent 活动时间线
document_type: spec
status: verified
updated: 2026-12-01
design: ../75-新站任务与Agent活动时间线设计.md
---

# SPEC-75：新站任务创建与 Agent 活动时间线

## 目标

让陌生站点可以从工作台直接创建待接入任务，不需要先选规则包或创建分组；让构建 Agent 的思考默认可见、可落盘，并能从任务树双击进入按构建版本切换的完整时间线。

## 任务与边界

| 任务 | 内容 | 负责人 | 允许修改 |
| --- | --- | --- | --- |
| T-01 | 任务创建允许空规则；无规则创建待接入 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_workbench.py` |
| T-02 | 独立任务首次接入创建隐藏宿主并回写规则 | OpenCode | `app/src/ecom_crawler/builds.py`、`runtime/store.py`、`runtime/models.py`、`app.py` |
| T-03 | 前端 URL 优先、规则可选、待接入提示 | OpenCode | `app/frontend/src/features/workbench/WorkbenchTaskDialog.tsx`、`lib/api.ts`、测试 |
| T-04 | 默认思考与 `agent-activity.jsonl` | OpenCode | `builds.py`、相关文档 |
| T-05 | 任务详情 Agent 活动视图、构建切换、双击入口 | OpenCode | `WorkbenchTaskDetailPage.tsx`、`WorkbenchPage.tsx`、测试 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`）由协调者更新。本切片不修改采集运行状态机、导出契约和规则激活门禁。

## 验收条件

- AC-01：`POST /api/workbench/tasks` 在缺少 `rule_id`／`rule_version` 时创建 `needs_onboarding` 任务，`batch_id` 为空，任务详情 `actions.needs_onboarding=true` 且 `can_start=true`。
- AC-02：对上述任务 `POST /api/workbench/tasks/{node_id}/start` 创建隐藏宿主批次和构建；隐藏批次不出现在 `/api/batches`；任务详情不展示该批次。
- AC-03：新建任务弹窗默认显示“自动匹配”，输入陌生 URL 后提示“未匹配到规则时会创建待接入任务”，提交体 `rule_id`／`rule_version` 为空且 `parent_id` 可为空。
- AC-04：构建默认 `reasoning_capture_enabled=true`、`reasoning_live=true`，结束后 `reasoning_retained=true`；`out/agent-activity.jsonl` 存在且含 reasoning 行。
- AC-05：任务详情 `?view=agent` 显示完整 `AgentActivityTimeline`；构建选择器列出同一站点的不同构建／规则版本；双击任务树节点进入该视图。
- AC-06：失败构建在任务树显示“构建失败”和“查看失败构建”，不把“接入”作为默认新建构建入口。

## 验证

```powershell
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -k hidden_onboarding -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q
cd app/frontend
npm run lint
npm run typecheck
npm test
npm run format:check
npm run build
```

8765 走查：

- 新建单个任务输入 `https://unknown.example/`，不建分组，创建后显示待接入。
- 双击任务节点进入 Agent 活动；构建选择器可见；运行中构建显示实时思考。
- 真实小样本构建 `build-a6d03ac1a6c1` 结束后检查 trace 和 `agent-activity.jsonl`。

## 证据

- 后端：本轮 `api` 242 项、`build` 165 项、`ruff` 通过。
- 前端：`WorkbenchPage.test.tsx` 41 项、`WorkbenchTaskDetailPage.test.tsx` 6 项、完整前端测试 363 项、lint／typecheck／format／build 通过。
- 真实构建：`build-a6d03ac1a6c1`（`skatepro.es` 独立任务，隐藏宿主 `b-61b0f99ee675`）首次因 `audit.blocks` schema 失败，继续原会话后 `PASSED` 6/6、EUR、0 失败、内容审计 0 缺口；任务绑定 `skatepro-es-build@2026.11.30-1`。
- 真实运行：`web-b3e0b3c1ee2d` 3/3 有效、0 失败、`COMPLETED`、`CURRENT`，导出 zip 含 9 列 CSV。
- 思考：`reasoning_retained=true`，`trace.json` 23 段 reasoning，`agent-activity.jsonl` 129 行。
- 8765：双击任务节点进入 `?view=agent`；Agent 活动视图显示构建选择器、规则版本和完整时间线；失败节点显示“构建失败／查看失败构建”。

2026-12-01 项目方确认视为验收通过，状态改为 `verified`。

## 未覆盖

- 隐藏宿主仍是批次/site 过渡实现；站点注册表拆分后复审。
- 历史构建入队时未开启 reasoning，任务时间线只显示工具／文本，并提示 OpenCode 会话 ID。
- 视觉证据、启动预览、正式限额、用户手册等后续项已记录在[待办](../75-新站任务与Agent活动时间线设计.md#待办2026-12-01)，不在本 spec 验收范围。
