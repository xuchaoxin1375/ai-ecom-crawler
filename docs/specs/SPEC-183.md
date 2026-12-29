---
title: 任务树导航与人工采集一致性修复
spec_id: SPEC-183
document_type: spec
status: verified
owner: OpenCode
design: ../145-任务树导航与人工采集一致性修复设计.md
updated: 2026-12-29
visual_review: 2026-12-29 8765 实际入口 1280×800 与 390×844 走查通过；任务树双击真实任务进入概览、Agent 页签正常、清理后任务树无残留节点；截图实际查看无文字裁切或控件重叠，几何检查 4 项通过；人工规则标识与 Agent 空态另以隔离路由探针查看布局。证据在仓库外 workbench/spec-183-ui-20261229/。
---

# SPEC-183 任务树导航与人工采集一致性修复

用户双击任务树任务时实际进入 Agent 活动，而不是节点提示和任务详情默认的概览；人工采集走查节点留在 8765 真实开发账本，人工规则在任务树和详情中也没有区别于普通商品规则的身份。本切片修复任务树默认导航、人工规则读模型与空态，并清理 `SPEC-127B` 走查残留。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 人工规则读模型与树数据量 | OpenCode | VERIFIED | `app/src/ecom_crawler/runtime/store.py`、`app/src/ecom_crawler/web/workbench_views.py`、`app/tests/test_workbench.py`、`app/tests/test_manual_runtime.py` |
| T2 工作台导航、人工标识与 Agent 空态 | OpenCode | VERIFIED | `app/frontend/src/lib/apiTypes.ts`、`app/frontend/src/features/workbench/WorkbenchPage.tsx`、`workbenchTreeRow.tsx`、`workbenchTreeStatus.tsx`、`WorkbenchTaskDetailPage.tsx` 及对应测试 |
| T3 走查残留清理 | OpenCode | VERIFIED | 8765 开发账本经产品清理 API；证据写入仓库外 `workbench/spec-183-cleanup-20261229/` |
| T4 文档与索引收口 | OpenCode | VERIFIED | `docs/145-任务树导航与人工采集一致性修复设计.md`、`docs/49-任务树与最近任务工作台设计.md`、`docs/75-新站任务与Agent活动时间线设计.md`、`docs/141-通用人工采集用户前提与技能边界.md`、`docs/142-接口发现与反爬诊断扩展计划.md`、`docs/143-构建期接口候选探针设计.md`、`docs/15-交接.md`、`docs/README.md`、`docs/specs/README.md`、本页 |

不在范围：通用人工采集 schema、样本、试跑、运行与导出行为；规则版本清理政策；新导航入口；真实站点访问与模型调用。

## 验收条件

- **AC-01 双击任务打开概览（MUST）**：任务树双击任务节点进入 `/workbench/tasks/{node_id}` 且不带 `?view=agent`；节点提示与任务详情说明一致；Agent 活动仍可从页签进入。
- **AC-02 人工规则身份与树数据量（MUST）**：已发布人工规则的树节点与任务详情返回 `rule_kind="manual"`；任务树显示“通用采集”标识，人工任务树数据量取 `records`；普通商品规则的显示与数据量不变。
- **AC-03 Agent 空态分流（MUST）**：无构建记录时，通用采集规则显示无构建记录说明与规则入口，已有规则但不属于通用采集显示无构建记录说明，无规则才显示“接入并生成规则”。
- **AC-04 走查残留清理（MUST）**：五个 `SPEC-127B` 走查节点及其草稿、样本、候选和运行数据通过产品清理 API 移除，不直接改账本；清理结果与清理后任务树记录在仓库外证据目录。
- **AC-05 文档与验证（MUST）**：设计文档、旧导航设计、人工采集前提与暂缓口径同步；后端定向测试、前端相关测试与 `npm run verify`、`ruff`、文档链接／示例／导出检查通过；8765 实际入口走查任务树双击、人工任务标识、Agent 空态和清理后的任务树。

## 验证方式与证据

- 后端：人工采集与工作台相关定向测试；`python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py ...`；`ruff check app`。
- 前端：相关测试文件与 `npm run verify`；构建后刷新 8765。
- 常驻入口：`python scripts/serve_dev.py restart` 后检查 8765 状态、健康接口与页面走查。
- 文档：`python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、`python scripts/export_docs.py`、`python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip`。

## 验证记录

2026-12-29，Windows，Python 3.13，Node 24；未调用模型，未访问新的真实站点。改动实现后的验证范围如下。

| 范围 | 实测结果 |
| --- | --- |
| 后端定向测试 | `all -k test_workbench_start_preview_and_start_run_manual_task -q`：1 项通过；`all -k test_tree_exposes_task_and_active_rule_versions -q`：1 项通过；`manual -q`：124 项通过；`api -k test_workbench -q`：125 项通过；`ruff check app` 全量通过 |
| 前端定向测试 | `npm test -- WorkbenchPage.tree.test.tsx WorkbenchTaskDetailPage.test.tsx workbenchTreeStatus.test.tsx`：3 文件 67 项通过 |
| 前端完整门禁 | `npm run verify`：`lint`、`typecheck`、`design:check`、130 个测试文件 912 项、`format:check`、`vite build` 全部通过 |
| 走查残留清理 | 通过 8765 产品 API 删除五个节点的 5 个 manual 草稿（均 200）并对每个节点执行 `delete_task` + `disposition=purge` 清理（均 200，无残留路径）；清理后任务树为 5 个节点（SkatePro España、fr、2026-12、tissus、tissus.net），五个目标节点均不存在；报告在仓库外 `workbench/spec-183-cleanup-20261229/cleanup-report.json` |
| 8765 重启与健康 | `python scripts/serve_dev.py restart` 后 status 显示 8765 与当前工作区一致，`GET /api/health` 200；任务树接口仅剩真实任务与目录，SkatePro España 的 `rule_kind=build`，五个走查节点不存在 |
| 8765 实际入口走查 | 1280×800 打开 `/workbench`：任务树无走查残留；双击 SkatePro España 进入 `http://127.0.0.1:8765/workbench/tasks/n-ff444e03c9a6`，URL 无 `?view=agent`，「概览」页签 `aria-selected=true`；点击 Agent 活动页签正常显示构建选择器与时间线；`/settings/collection` 显示通用人工采集开关与已开启说明；控制台和页面错误均为 0；报告在仓库外 `workbench/spec-183-ui-20261229/walkthrough-report.json` |
| 人工规则状态布局探针 | 由于清理后 8765 不再保留人工任务，使用隔离路由探针渲染人工规则详情：1280×800 显示“通用采集规则”徽标与“管理通用采集草稿”入口；Agent 活动空态显示说明与“查看通用采集规则”，无“接入并生成规则”，页面无横向溢出、控制台 0 错误；报告与截图在 `workbench/spec-183-ui-20261229/manual-state-probe.json`、`manual-overview-mock-1280x800.png`、`manual-agent-empty-mock-1280x800.png`。真实数据链路由后端测试与前端组件测试覆盖 |
| 几何检查 | `python -X utf8 -m uv run --project app --extra dev --frozen python scripts/check_ui_geometry.py --base-url http://127.0.0.1:8765 --path /workbench --path /workbench/tasks/n-ff444e03c9a6 --viewports 1280x800,390x844`：4 项 PASS，无控制台错误；几何截图在仓库外 `workbench/spec-183-ui-20261229/geometry/` |
| 视觉审阅 | 实际查看 `workbench-1280x800.png`、`task-overview-1280x800.png`、`task-agent-1280x800.png`、`settings-collection-1280x800.png`、两张人工状态探针图与 390×844 几何截图：任务树无残留节点；任务详情默认「概览」选中；页签、徽标与按钮未裁切、未重叠；窄屏无页面级横向溢出 |
| 文档检查 | `check_docs_links.py --require-tracked`：344 个文件、3,722 条链接通过；`check_examples.py` 通过；`export_docs.py` 导出 356 个文件，`--check dist/ai-ecom-crawler-docs.zip` 复核通过 |
| 范围边界 | 规则版本仍按既有清理政策保留；未改通用人工采集 schema、运行与导出；未改规则版本清理政策；人工状态布局探针使用路由 mock，不作为真实人工任务数据验收；本轮未访问真实站点或调用模型 |

2026-12-29 用户验收通过。

## 回退

按提交恢复 `WorkbenchPage.openNodeDetail` 的任务跳转目标、移除 `rule_kind`／人工数据量分支与前端人工标识/空态，撤回文档同步改动；走查节点清理不随代码回退，清理报告保留在仓库外证据目录。
