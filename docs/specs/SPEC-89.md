---
title: 页眉运行时间与资源历史
spec_id: SPEC-89
document_type: spec
status: verified
owner: OpenCode
design: ../89-页眉运行时间与资源历史设计.md
updated: 2026-12-03
---

# SPEC-89：页眉运行时间与资源历史

## 目标

页眉左侧常驻显示本次服务运行时长和启动日期时间，右侧同时显示 CPU、内存、磁盘和 Agent 运行状态；资源采样提高到 5 秒级，磁盘可降频；系统设置页「资源与运行」提供最近 5 分钟历史负载曲线。

## 非目标

- 不引入独立监控服务、时序数据库、告警或历史文件持久化。
- 不改变任务调度、状态机、计数口径、数据库结构、导出和现有写接口。
- 不把浏览器子进程内存拆分到指标里，不做 CPU 瞬时峰值。
- 不引入新的前端图表依赖；复用项目已有 ECharts 懒加载运行时。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 采样历史 | OpenCode | `app/src/ecom_crawler/runtime/system_metrics.py`、`app/tests/test_system_metrics.py` | 任务、数据库、进程模型 | 无 | 5 秒采样历史、磁盘 30 秒缓存、最近快照复用、不可用不写历史；单元测试通过 |
| T-02 指标接口 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_web.py`、`app/schemas/openapi.json` | `/api/system` 现有字段和其他写接口 | T-01 | `GET /api/system/metrics` 返回运行时长、资源、磁盘和历史；`/api/system` 兼容；api 测试通过 |
| T-03 页眉指标 | OpenCode | `app/frontend/src/app/AppShell.tsx`、`app/frontend/src/app/HeaderStatus.tsx`、`HeaderStatus.test.tsx`、`HeaderAgentStatus.test.tsx`、`app/frontend/src/lib/api.ts`、`lib/systemMetrics.ts`、`lib/systemInfo.ts` | 侧边栏、导航、任务页面 | T-02 | 左侧运行时长与启动时间；右侧 CPU／内存／磁盘和 Agent 运行状态；5 秒资源轮询、15 秒系统状态轮询；窄屏紧凑；不可用隐藏；测试通过 |
| T-04 资源历史图 | OpenCode | `app/frontend/src/features/settings/ResourceGauges.tsx`、`ResourceHistoryChart.tsx`、`ResourceHistoryCanvas.tsx`、`resourceChart.ts`、`ResourceHistoryChart.test.tsx`、`RuntimeSettingsPage.tsx`（设置页拆分后由该页承载） | 系统设置其他卡片、任务分析图 | T-02 | 设置页仪表改用 metrics；ECharts 参考稿控制、最近 5 分钟曲线、底部时间区间、悬停与空态；测试通过 |
| T-05 文档与走查 | OpenCode | `docs/89-页眉运行时间与资源历史设计.md`、`docs/adr/0040-资源历史采样与页眉指标.md`、`docs/42-系统设置页设计.md`、`docs/21-开工前检查清单.md`、`docs/README.md`、`docs/specs/README.md`、`docs/15-交接.md` | 其他业务文档 | T-01～T-04 | 文档链接、导出和 8765 走查通过；证据写回 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）只由协调者更新；本切片不改数据库和构建状态机。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 服务端每 5 秒采样 CPU／内存并保留最近 300 秒历史；磁盘最多每 30 秒刷新一次，采样点复用最近磁盘读数；不可用或失败采样不写入历史。 |
| AC-02 | MUST | `GET /api/system/metrics` 返回 `started_at`、`uptime_seconds`、`resources`、`storage`、`history`；`history.window_seconds=300`，点含 `sampled_at`、`cpu_percent`、`memory_percent`、`disk_percent`；不返回任务／构建计数。 |
| AC-03 | MUST | `/api/system` 的 `resources` 和 `storage` 仍返回且结构兼容；采样线程随 lifespan 启动和停止，停止后不残留线程。 |
| AC-04 | MUST | 页眉左侧显示人类可读的本次服务运行时长和启动日期时间（`1440px` 以上可见启动时间）；`title`／`aria-label` 始终提供含秒的启动时间。 |
| AC-05 | MUST | 页眉右侧显示 CPU、内存、磁盘三项；每 5 秒轮询；颜色阈值之外保留完整 `title` 和无障碍名称；不可用或字段为空时隐藏资源胶囊。 |
| AC-06 | MUST | 窄屏（390）页眉保留运行时间和三项紧凑指标，不产生页面级横向溢出；Agent 状态胶囊在 `xl` 以下隐藏，启动时间在 `1440px` 以下隐藏。 |
| AC-07 | MUST | 系统设置页「资源与运行」使用 metrics 数据；复用 ECharts 参考稿组件显示最近 5 分钟 CPU／内存／磁盘曲线，标题旁写明窗口、采样间隔和当前点数，横轴使用真实 `HH:MM:SS`；三个系列用实线／虚线／点线区分，图例可切换显隐并带 `aria-pressed`；支持曲线／折线、节点、线宽、动画、底部时间区间、暂停／继续、悬停读数、0 点空态和 1 点提示。 |
| AC-08 | MUST | 后端 api 分组和 ruff、前端测试、lint、typecheck、format、build、文档链接与导出通过；8765 走查页眉和设置页，控制台无项目错误。 |
| AC-09 | MUST | 页眉右侧显示 Agent 运行状态胶囊，按运行中 → 排队 → 暂停 → 空闲显示主要状态；`xl` 以上可见，点击进入 Agent 运行记录并带对应 `state` 筛选，空闲时进入 `/tasks`；完整计数写入 `title` 和 `aria-label`。 |

## 验证

后端：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
```

前端：

```powershell
cd app/frontend
npm test
npm run lint
npm run typecheck
npm run format:check
npm run build
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

8765：

- 打开 `http://127.0.0.1:8765/workbench`，检查页眉左侧运行时间／启动时间、右侧 Agent 状态与三项指标和窄屏布局；点击 Agent 胶囊应进入带 `state` 筛选的 Agent 运行记录。
- 打开 `http://127.0.0.1:8765/settings/runtime`，检查仪表、最近 5 分钟曲线、悬停读数、空态和刷新节奏；旧 `?focus=resources` 链接应重定向到 runtime。
- 不新增真实采集请求或模型调用。

## 证据

- 设计：[89-页眉运行时间与资源历史设计](../89-页眉运行时间与资源历史设计.md)。
- 决策：[ADR 0040](../adr/0040-资源历史采样与页眉指标.md)。
- 后端：`api` 分组 211 项通过，`ruff check app` 通过；`test_system_metrics` 9 项覆盖历史、磁盘缓存、最近快照、线程启停和不可用回退；`test_web` 覆盖 `/api/system/metrics`。
- 前端：454 项测试、lint、typecheck、format、build 通过；`HeaderStatus` 覆盖运行时长、启动时间和三项资源独立着色，`HeaderAgentStatus` 覆盖运行中／排队／暂停／空闲状态与跳转，`ResourceHistoryChart` 覆盖参考稿控制、系列显隐、曲线／折线、节点、动画、暂停／继续、本地持久化、单点和空态，系统设置页覆盖仪表与图表占位断言。
- 8765：服务重启后加载新构建；320／390／768／1024／1280／1440／1536／1719 页眉无页面级横向溢出（Agent 胶囊在 `xl` 以下隐藏，启动时间在 `1440px` 以下隐藏，320 下服务状态胶囊隐藏）；设置页 `/settings/runtime` 显示资源区，旧 `?focus=resources` 重定向可用；曲线在页面关闭期间继续由服务端积累，重新打开后可见约 5 分钟、约 60 个点；ECharts 曲线、节点、曲线／折线、动画、图例显隐、底部时间区间、暂停／继续和悬停读数已走查。关键截图在本次会话记录中。
- 项目方验收：2026-12-03 通过。

## 风险与回滚

- 后台采样线程需要随服务关闭；已在 lifespan 中 stop + join，若线程未退出记录 warning。
- 历史只在内存中，重启清空；不承担长期审计。
- 窄屏页眉在 320–390 需要继续检查；若三项指标仍拥挤，优先隐藏文字标签而不是移除指标。
- 回退按 ADR 0040：移除线程、历史、`/api/system/metrics` 和新展示，恢复 ADR 0026 单点视图；无数据库迁移。
