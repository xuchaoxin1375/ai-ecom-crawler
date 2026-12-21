---
title: 工作台测试拆分与夹具精简
spec_id: SPEC-137
document_type: spec
status: verified
owner: Codex
design: ../23-测试策略.md
updated: 2026-12-21
---

# SPEC-137 工作台测试拆分与夹具精简

## 用户结果

承接 [SPEC-136](SPEC-136.md#后续计划)。开发者可以按工作台功能选择测试文件，仍能用一个前缀运行原来的全部页面场景。后端纯视图验证不应启动 Web 应用，接口测试保留完整 FastAPI 路由、中间件与每例独立的临时 SQLite。

## 范围与验收

复用现有 Vitest、React Testing Library 和 unittest。首批提交 `cb21b93` 为本轮基线。只调整离线测试，页面行为、生产 API、CI 触发条件、并发上限和分片权重保持原样。出现遗漏、隔离问题或新失败时按任务恢复对应夹具，按原场景复测。

| AC | 可观察结果 | 验证 |
| --- | --- | --- |
| AC-01 | 页面测试按行为拆分，共享合成数据和请求桩，保留原有测试名、断言和失败分支 | 比较拆分前后测试体，按文件前缀执行原 71 项，记录墙钟 |
| AC-02 | 请求桩提供符合任务事件接口的序号和分页数据，日志渲染不再出现列表 key 告警 | 前端类型检查、页面定向测试、完整 verify |
| AC-03 | 后端视图测试不创建应用，API 夹具避免重复初始化同一账本，无跨用例共享 | 对照应用与账本构造次数、工作台模块完整回归、Ruff |
| AC-04 | 现行文档能选取全部工作台页面场景或单个领域 | 运行定向命令与文档四项检查 |

## 任务与边界

| 任务 | AC | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- | --- |
| T1 前端分组 | 01、02 | Codex | VERIFIED | `app/frontend/src/features/workbench/WorkbenchPage.test.tsx`、同目录 `WorkbenchPage.*.test.tsx`、`workbenchPageFixtures.ts` |
| T2 后端夹具 | 03 | Codex | VERIFIED | `app/tests/test_workbench.py` |
| T3 验证与交接 | 04 | Codex | VERIFIED | `docs/specs/SPEC-137.md`、`docs/specs/README.md`、`docs/23-测试策略.md`、`docs/15-交接.md` |

## 验证记录

- 前端单文件基线为 71 项，Vitest 12.46 秒，含 npm 启动约 13.04 秒。单独运行观察到 WorkbenchLogView 的列表 key 告警。
- 后端试验曾在进程内临时排除六组无关路由。四条用例只节省约 0.2 秒且改变路由集合，未采纳。

### 2026-12-20 本地结果

| AC | 证据 |
| --- | --- |
| 01 | 对比 `cb21b93` 与四个文件，剥离共享夹具和文件间空行后，70 个测试块的文本与出现次数完全一致，参数化后共 71 项。在 `app/frontend` 以 `npm test -- src/features/workbench/WorkbenchPage --reporter=verbose` 执行四组，Vitest 5.24 秒，含启动 5.84 秒。原单文件同报告模式 13.04 秒。默认报告模式复核 71 项通过，含启动 5.98 秒。 |
| 02 | 历史事件桩用 `satisfies TaskEventHistoryPage` 校验，页面定向回归未再出现列表 key 警告。`npm run verify` 通过，121 文件 792 项，Vitest 18.77 秒，完整命令 55.71 秒。保留既有 jsdom 导航提示。未改生产页面或交互。 |
| 03 | 在同一 Python 进程交错运行旧、新、新、旧夹具，用包装原实现的计数器记录 `create_app` 和 `TaskStore._init_schema`。结果缓存、继续资格、移动节点、创建启动与最近运行四例，应用 4 → 2 次，账本初始化 8 → 2 次，应用使用不同临时账本。原实现 1.65／1.49 秒，新实现 0.95／0.95 秒。 |
| 03 | 从仓库根运行 `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -k test_workbench. -q`，108 项全过，无跳过，含启动 51.48 秒。Ruff 通过。仅修改独立模块夹具，未调整共享测试设施。 |
| 04 | [工作台测试入口](../23-测试策略.md#前端测试怎么跑)已更新。树文件按 `-t "opens rename and dissolve dialogs"` 选中 1 项并通过，另 21 项未选中。 |

本轮仅对照同一组工作台场景。前端总测试数保持不变，后端保留全部原用例 ID。工作台单模块串行仍需约 50 秒，日常编辑先按行为筛选。全量分片校准与 CI 分流仍按 [SPEC-136](SPEC-136.md#后续计划) 单独评估。

## 本地验收复核

2026-12-21，基线 `2000207`，Windows、Python 3.13.13。按现行文件前缀执行工作台前端测试，6 文件 99 项通过。工作台后端 `api -k test_workbench. --jobs 4 -q` 125 项、前端全量 874 项与后端全量 1,289 项通过。保留原 71 项拆分时的同用例对照，当前增长后的测试数不用于计算拆分收益。

仓库外复跑日志见 `workbench/spec-followup-acceptance-20261221/`。
