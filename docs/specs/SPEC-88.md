---
title: 运行日志请求结果与阅读交互
spec_id: SPEC-88
document_type: spec
status: verified
owner: OpenCode
design: ../88-运行日志请求结果与阅读交互设计.md
updated: 2026-12-02
---

# SPEC-88：运行日志请求结果与阅读交互

## 目标

让工作台「运行日志」显示 `item_finished` 的最终 HTTP 状态、引擎和耗时；让工作台运行日志与任务详情请求日志都支持“最新在上／最旧在上”、明确的自动跟随开关和固定悬浮“跳到最新”按钮；同时统一日志区域的点击可发现性。

## 非目标

- 不把每次 `http_attempt` 并入工作台运行日志。
- 不做全站可点击元素改版；其他页面只记录候选清单。
- 不改变任务状态机、计数口径、请求日志记录格式、导出格式和构建时间线。
- 不重写历史事件文件；旧事件在读取时派生状态字段，不新增数据库表或迁移。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 抓取结果元数据 | OpenCode | `app/src/ecom_crawler/runtime/fetcher.py`、`runtime/browser.py`、`runtime/stealth.py`、`app/tests/test_fetcher.py`、`test_browser.py`、`test_stealth.py` | 抓取重试和限流语义 | 无 | 三种引擎的 `FetchResult.meta` 含 `engine`、`duration_ms`；传输失败也带最近一次尝试的耗时 |
| T-02 运行事件字段 | OpenCode | `app/src/ecom_crawler/runtime/runner.py`、`app/tests/test_runtime.py`、`test_control_flow.py` | `items.jsonl`、商品结果和 CSV | T-01 | `item_finished` 有抓取时写 `http_status`、`engine`、`duration_ms`；无抓取不写；重试不串项 |
| T-03 请求日志排序 API | OpenCode | `app/src/ecom_crawler/runtime/request_log.py`、`app/src/ecom_crawler/web/app.py`、`app/tests/test_request_log.py`、`test_task_requests_api.py` | 请求日志记录格式和现有筛选语义 | 无 | `order=asc` 第一页、深页、越界、筛选组合和 ETag 正确；非法顺序 422 |
| T-07 旧事件读取时补全 | OpenCode | `app/src/ecom_crawler/runtime/request_log.py`、`app/src/ecom_crawler/web/app.py`、`app/tests/test_request_log.py`、`test_task_requests_api.py` | 历史 `events.ndjson` 文件 | T-03 | 旧 `item_finished` 按 URL 和事件时间匹配最后一次请求，补 `http_status`、`engine`、`duration_ms`；索引按文件版本缓存；不重写历史文件 |
| T-04 工作台运行日志 | OpenCode | `app/frontend/src/features/workbench/WorkbenchLogView.tsx`、`taskLog.ts`、`WorkbenchPage.tsx`、`WorkbenchPage.test.tsx`、`taskLog.test.ts`、`WorkbenchLogView.test.tsx` | 事件流、历史游标和虚拟列表窗口上限 | T-02、T-07 | 默认最新在上、顺序持久化；自动跟随开关和状态文字分离；悬浮跳到最新在两个方向都正确；状态列显示 200／429／失败／未知／— |
| T-05 请求日志交互 | OpenCode | `app/frontend/src/features/tasks/TaskRequestLogSection.tsx`、`TaskRequestLogSection.test.tsx`、`app/frontend/src/lib/api.ts`、`app/frontend/src/lib/api.test.ts` | 现有筛选、搜索和自动刷新 | T-03 | 顺序选择器持久化；切换回第一页；最新页计算和悬浮按钮正确；请求带 `order` |
| T-06 点击可发现性与回归 | OpenCode | 上述前端文件、`app/frontend/src/components/ui/Switch.tsx`、`docs/35-前端设计系统与视觉方向.md`、`docs/51-任务运行日志查看器设计.md`、`docs/64-请求日志与任务明细收敛设计.md`、`docs/adr/0027-任务运行日志查看器与增量加载.md`、`docs/15-交接.md`、`docs/README.md`、`docs/specs/README.md` | 其他页面组件 | T-04、T-05 | 日志工具栏无状态型伪按钮；日志行保留整行点击、焦点环和 title，不强制箭头；文档、测试、8765 走查和证据齐全 |
| T-09 CF 风格表格与列宽 | OpenCode | `WorkbenchLogView.tsx`、`WorkbenchLogView.test.tsx`、`WorkbenchPage.test.tsx` | `DataTable.tsx` 的默认渲染模式、其他表格 | T-04 | 虚拟化保留；复用 `useColumnWidths`／`ColumnResizeHandle`；列宽持久化、键盘/双击还原；div ARIA table 角色和索引完整；表头/表体横滚同步 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）只由协调者更新；本切片不改数据库和构建状态机。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 静态、浏览器、stealth 抓取返回的 `FetchResult.meta` 包含 `engine` 和 `duration_ms`；传输失败时也有可用的最近一次耗时；旧假 fetcher 不提供 meta 时不报错。 |
| AC-02 | MUST | 有抓取的 `item_finished` 写入 `http_status`、`engine`、`duration_ms`；`http_status=0` 表示传输失败；预取、取消收尾和无抓取不写字段；重试后字段对应最后一次尝试。 |
| AC-03 | MUST | `GET /api/tasks/{task_id}/requests` 支持 `order=desc|asc`；升序第一页、深页、越界页、筛选组合、`total`、`quick_counts` 和 ETag 正确；非法顺序 422。 |
| AC-10 | MUST | 旧 `item_finished` 没有字段时，`/events/history` 和 SSE 增量按 URL 和事件时间从 `requests.ndjson` 补出 `http_status`、`engine`、`duration_ms`；匹配不到不补；新事件字段不被覆盖；历史事件文件不改写；索引按文件版本缓存。 |
| AC-04 | MUST | 工作台运行日志默认最新在上，可切到最旧在上并记住；顺序只反转已加载窗口，不改变 `seq` 和加载更早游标；两个方向下自动跟随和“跳到最新”都滚到正确端。 |
| AC-05 | MUST | 自动跟随改为可见 `Switch` + 独立状态文字；用户离开最新位置后开关关闭并累计新事件数；滚回最新位置不自动开启；点击“跳到最新”恢复跟随并清空计数。 |
| AC-06 | MUST | 请求日志有“最新在上／最旧在上”选择器并持久化；切换回到第一页；不在最新页且区块可见时显示固定悬浮“跳到最新”，点击切到最新页并滚回区块。 |
| AC-07 | MUST | 工作台新增独立「状态」列：有状态显示 `200`／`429`，传输失败显示“失败”，有事件但无匹配请求显示“未知”，非请求事件显示“—”；结果列不重复状态码，保留状态、引擎和耗时；窄屏仍能看到状态徽标。 |
| AC-08 | MUST | 日志工具栏的开关、选择器、复制、加载更早和浮动按钮都有明确可点击外观；日志行保持整行点击、`cursor-pointer`、悬停/焦点环和“查看事件详情” title，不强制行尾箭头；不再用状态点 + 文字充当按钮。 |
| AC-09 | MUST | 后端 `request_log`／`api`／`build` 分组、`ruff`，前端测试、lint、typecheck、format、build，文档链接与导出通过；1280／390 走查无页面级横向溢出、控制台无项目错误。 |
| AC-12 | MUST | 运行日志保留虚拟化，复用 `useColumnWidths`／`ColumnResizeHandle`；列宽按列 id 持久化，支持拖动、键盘 8/32、Home/End、Enter/双击还原；div ARIA table 角色、行列索引、键盘和表头/表体横滚同步完整；窄屏无页面级横向溢出。 |

## 验证

后端：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q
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

- 用已有运行记录打开工作台「运行日志」，核对旧事件、新字段 fixture、两种顺序、跟随开关、悬浮按钮和详情行。
- 打开任务详情「请求日志」，核对两种顺序、分页、最新页跳转和悬浮按钮。
- 键盘走查开关、选择器、复制、加载更早、日志行和浮动按钮；检查焦点环与可读名称。
- 不新增真实采集请求或模型调用。

## 证据

- 设计：[88-运行日志请求结果与阅读交互设计](../88-运行日志请求结果与阅读交互设计.md)。
- 证据目录：仓库外 `workbench/log-reading-20261202/`。
- 截图：`workbench-log-1280.png`、`request-log-1280.png`、`workbench-log-390.png`、`request-log-390.png`；1280 图展示 CF 表头、状态列和列宽把手。
- 8765 走查对象：`web-133eac730ade`，工作台运行日志 29 条、请求日志 26 条；旧 `item_finished` 状态列派生为 200／static／耗时，任务结束行为 `—`；验证最新／最旧排序、跟随开关、悬浮“跳到最新”、1280／390 无页面级横向溢出。
- 项目方验收通过（2026-12-02）；确认最后一列表头短线移除、列宽拖动/键盘/还原和状态列可用。

## 风险与回滚

- 事件字段是追加的；旧事件、旧客户端和旧账本保持兼容。回滚时可忽略新字段，不需要迁移。
- 顺序反转只作用于已加载窗口；若 20,000 条窗口出现明显卡顿，回退为仅提供“最旧在上”或降低窗口上限，不改变接口。
- 请求日志 `order` 是增量参数；回滚删除参数和前端选择器即可，旧调用默认 `desc` 保持原行为。
- 固定悬浮按钮可能遮挡内容；可通过调整位置或改为区块底部按钮回退，但不回到“仅在新事件时出现”的旧行为。
- 旧事件派生依赖 `requests.ndjson` 与事件时间；请求文件被清理或时间精度不足时显示“未知”，不伪造状态。

## 实现状态

2026-12-02：T-01～T-09 已实现，项目方验收通过。

- 抓取引擎 `FetchResult.meta`、`item_finished` 字段和请求日志 `order` 已完成；OpenAPI 快照已重生成。
- 旧事件读取时从 `requests.ndjson` 派生状态、引擎和耗时，`events/history` 与 SSE 共用；历史文件不改写。
- 工作台运行日志新增独立「状态」列，显示 200／429／失败／未知／—；结果列保留状态、引擎和耗时；行尾不加强制箭头。
- 运行日志改为 `div` ARIA table，复用 `useColumnWidths`／`ColumnResizeHandle`；列宽持久化、键盘调整/还原、表头/表体横滚同步。
- 工作台运行日志和请求日志的排序、开关、悬浮按钮和可点击外观已完成。
- 后端 `api` 257 项、`build` 195 项、`ruff` 通过；前端 422 项、lint、typecheck、format、build 通过。
- 8765 重启后走查 `web-133eac730ade`：旧 `item_finished` 派生为 200／static／耗时，工作台 29 条事件、请求日志 26 条；最新／最旧排序、跟随开关、悬浮“跳到最新”、列宽拖动/键盘/还原、表头/表体横滚同步、1280／390 无页面级横向溢出通过。
- 未覆盖：真实多页请求日志的悬浮按钮；429／失败／未知状态由组件和后端测试覆盖；触屏单指数值宽度入口未实现。
