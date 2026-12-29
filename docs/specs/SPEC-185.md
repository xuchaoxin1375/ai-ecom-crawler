---
title: 通用人工采集正式运行读模型与导航修复
spec_id: SPEC-185
document_type: spec
status: verified
owner: OpenCode
design: ../147-通用人工采集正式运行读模型与导航修复设计.md
updated: 2026-12-29
visual_review: 2026-12-29 在 8765 对任务 n-6927ed09828b 的真实正式运行（web-mylussocasa.co.uk-20261229-052200-5fcb3a）核对工作台最近运行、通用记录页签、运行摘要、运行配置、/tasks 列表、运行详情分析以及双击进入任务详情数据页；截图与检查记录在仓库外 workbench/manual-run-readmodel-20261229/。
---

# SPEC-185 通用人工采集正式运行读模型与导航修复

任务 `n-6927ed09828b` 的正式人工运行写入了 59 条通用记录和 3 页，但工作台最近运行、运行摘要、实时数据、运行配置、`/tasks` 列表与运行分析仍按商品字段统计，出现 `0%`、`0 / —`、`0 / 0 / 0` 和“没有有效商品”；双击最近运行行落到 `/tasks/{run_id}` 的 Agent 运行记录上下文。本切片修复人工运行的展示口径与工作台双击导航，不改变采集、试跑、运行器、导出或规则版本清理。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 后端人工运行分析摘要与时间桶 | OpenCode | VERIFIED | `app/src/ecom_crawler/runtime/analysis.py`、`app/tests/test_analysis.py` |
| T2 前端人工运行计数与工作台读模型 | OpenCode | VERIFIED | `app/frontend/src/lib/runCounts.ts`、`app/frontend/src/lib/apiTypes.ts`、`app/frontend/src/features/workbench/` 相关组件与测试、`app/frontend/src/features/tasks/TasksPage.tsx`、`TasksPage.test.tsx`、`TaskDetailPage.test.tsx`、`app/frontend/src/features/tasks/analysis/RunAnalysisPanel.tsx`、`TaskRuntimeFacts.tsx` |
| T3 运行详情分析与任务列表口径 | OpenCode | VERIFIED | 同上 `RunAnalysisPanel.tsx`、`TaskDetailPage.test.tsx`、`TasksPage.tsx` |
| T4 设计、规格与交接文档 | OpenCode | VERIFIED | `docs/147`、`docs/49`、`docs/15-交接.md`、`docs/README.md`、`docs/specs/README.md`、`docs/specs/SPEC-185.md` |

不在范围：`manual-v1` schema、样本抓取、试跑证据、正式运行器、导出格式、商品/发现任务的统计口径、规则版本清理政策与任务数据清理。

## 验收条件

- **AC-01 工作台最近运行显示人工计数（MUST）**：人工运行的「进度」列显示记录数与已扫描页数，不再显示 `0%` 或 `0 / —`；「结果」列显示记录与重复／冲突，不显示商品有效数；表头汇总显示「通用记录」；人工运行标签显示「通用采集 · 正式／试采」；字段视图对应列不显示 0。
- **AC-02 工作台下方面板显示通用记录（MUST）**：人工运行的「实时数据」页签改名为「通用记录」，复用 `ManualRecordsPreview` 显示记录、搜索、分页和清理状态，不请求商品 `items` 接口，不显示“没有有效商品”；「运行摘要」显示通用记录、已扫描页、匹配、重复／冲突、失败与数据状态；「运行配置」摘要使用相同人工口径。
- **AC-03 运行列表与运行分析不再出现商品 0 口径（MUST）**：`/tasks` 人工运行结果列显示 `N 条记录 · 失败 X · 重复 Y`，覆盖显示「不适用」；后端 `/api/tasks/{id}/analysis` 对人工运行返回 `summary.manual` 与基于 `manual_page_committed` 的时间桶，`processed`、`valid`、`discovered_urls`、`product_candidates` 不再全为 0；运行详情「运行分析」显示通用记录产出、已扫描页与匹配，隐藏商品有效率／失败率、失败构成与发现预算；请求事实吞吐单位为条／分钟。
- **AC-04 最近运行双击进入任务详情（MUST）**：双击属于任务树节点的人工或普通运行，进入 `/workbench/tasks/{node_id}?view=data`；双击未加入任务树的运行回退到 `/tasks/{run_id}`；最近运行提示为「双击打开任务详情」；菜单与运行摘要的完整运行详情入口保持 `/tasks/{run_id}`。
- **AC-05 验证与文档（MUST）**：新增后端分析人工测试、前端人工行/面板/导航/运行分析测试；受影响后端分组、`ruff check app`、前端 `npm run verify`、文档链接／示例／导出检查通过；8765 实际入口核对任务 `n-6927ed09828b` 的 59 条记录、3 页、双击导航、控制台 0 错误与 390 无横向溢出。

## 验证方式与证据

- 后端：`python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py telemetry -q`、`ruff check app`。
- 前端：`npm test -- src/features/workbench/WorkbenchPage.recent.test.tsx src/features/workbench/WorkbenchRunConfigPanel.test.tsx src/features/tasks/TasksPage.test.tsx src/features/tasks/TaskDetailPage.test.tsx`、`npm run verify`。
- 真实入口：`python scripts/serve_dev.py restart` 后打开 `http://127.0.0.1:8765/workbench`、`/tasks`、`/tasks/web-mylussocasa.co.uk-20261229-052200-5fcb3a` 与 `/workbench/tasks/n-6927ed09828b?view=data`；截图与记录在仓库外 `workbench/manual-run-readmodel-20261229/`。
- 文档：`python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、`python scripts/export_docs.py`、`python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip`。

## 验证记录

2026-12-29，Windows，Python 3.13，Node 24；真实站点任务使用 8765 已有任务 `n-6927ed09828b` 与运行 `web-mylussocasa.co.uk-20261229-052200-5fcb3a`。

| 范围 | 实测结果 |
| --- | --- |
| 8765 实际入口 | 工作台最近运行行：59 条记录、已扫描 3 页、重复 0 · 冲突 0、标签「通用采集 · 正式」；表头：有效商品 6,512 · 通用记录 59 · 失败 4；通用记录页签显示 59 条并渲染表格；运行摘要：通用记录 59 条、已扫描页 3 页、匹配 59、重复／冲突 0/0；运行配置：通用记录 59、已扫描页 3；双击进入 `/workbench/tasks/n-6927ed09828b?view=data` 且 59 条可见；`/tasks` 显示 `59 条记录 · 失败 0 · 重复 0`、覆盖不适用；运行详情运行分析显示通用记录产出 59 / 3 页 / 匹配 59；分析 API `summary.manual` 为 `{records:59,pages:3,matched:59,duplicates:0,conflicts:0}`；控制台错误 0；390 宽度四个页面 `scrollWidth <= 390`（workbench 390、tasks/run/task 375）。验证记录在仓库外 `workbench/manual-run-readmodel-20261229/verification.json`。 |
| 后端测试 | `telemetry` 65 项通过（含新增人工分析测试）；`manual` 126 项通过；`api -k test_workbench` 125 项通过；`ruff check app` 通过 |
| 前端测试 | 定向 5 个文件 77 项通过；`npm run verify`：`lint`、`typecheck`、`design:check`、130 个测试文件 927 项、`format:check`、`vite build` 全部通过 |
| 文档检查 | `check_docs_links.py --require-tracked`：348 个文件 3,744 条链接通过；`check_examples.py` 通过；`export_docs.py` 导出 360 个文件，`--check dist/ai-ecom-crawler-docs.zip` 复核通过 |
| 范围边界 | 未改 schema、运行器、试跑证据、导出与清理政策；任务 n-6927ed09828b 的配置、草稿、样本与规则保持不变。 |

2026-12-29 用户验收通过。

## 回退

按提交恢复 `runtime/analysis.py` 的人工分支与 `test_analysis.py`，以及前端 `lib/runCounts.ts`、`workbenchRecentColumns.tsx`、`WorkbenchPage.tsx`、`WorkbenchRunTabPanels.tsx`、`WorkbenchRunConfigPanel.tsx`、`TasksPage.tsx`、`RunAnalysisPanel.tsx`、`TaskRuntimeFacts.tsx`、相关测试与文档；不涉及账本迁移。
