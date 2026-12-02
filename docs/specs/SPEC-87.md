---
title: Agent 时间线写入代码视图与滚动修复
spec_id: SPEC-87
document_type: spec
status: verified
owner: OpenCode
design: ../87-Agent时间线写入代码视图设计.md
updated: 2026-12-02
---

# SPEC-87：Agent 时间线写入代码视图与滚动修复

## 目标

让 `write` 工具显示有界代码视图，并修复构建详情 Agent 时间线下方的页面空白与“回到最新”滚动问题。

## 非目标

- 不实现完整文件查看器、编辑、保存或运行。
- 不引入新的语法高亮库；首版是等宽代码和行号。
- 不回填旧 trace 的写入正文。
- 不改变构建状态机、验证、候选安装或导出。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 写入预览 | OpenCode | `app/src/ecom_crawler/harness/trace.py`、`app/tests/test_trace.py` | 现有 `_tool_input` 摘要 | 无 | `summarize_tool_write()` 有路径、正文、行数、截断；非 write 和缺 content 返回 None |
| T-02 投影与回查 | OpenCode | `app/src/ecom_crawler/harness/opencode_events.py`、`app/src/ecom_crawler/harness/adapter.py`、`app/src/ecom_crawler/builds.py`、对应测试 | 构建状态机 | T-01 | trace／live 保留 `write`；adapter 在 write 完成时回查；48k 预算从最旧省略 |
| T-03 前端代码视图 | OpenCode | `app/frontend/src/lib/api.ts`、`features/activity/AgentActivityRows.tsx`、`features/sites/buildTimelineModel.ts`、对应测试 | 经典时间线默认展开 | T-02 | write 独立行、小写入展开、代码行号、截断和旧写入空态正确 |
| T-04 布局与滚动 | OpenCode | `AgentConversationNext.tsx`、`AgentActivityTimeline.tsx`、对应测试 | 日志内容排序 | T-03 | 日志 `relative`，页面无假空白；“回到最新”可滚到底部 |
| T-05 回归与证据 | OpenCode | `app/tests/`、前端测试、`docs/` | 真实模型调用 | T-01～T-04 | 后端 build／api、ruff、前端测试/lint/typecheck/format/build、8765 走查和文档检查通过 |

共享文件只由协调者更新；本切片不改后端 API 路由和数据库。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | `summarize_tool_write()` 正确返回 `write` 的 path、content、line_count 和 truncated；非 write、缺少 content、无可读路径时返回 None。 |
| AC-02 | MUST | trace 和 live timeline 保留 `write`；OpenCode adapter 在 write 完成且事件无预览时回查 session part；回查失败不阻塞构建。 |
| AC-03 | MUST | timeline 写入预算 48,000 字符，超预算从最旧开始置空 content 并标记 omitted，保留路径、行数和工具输出。 |
| AC-04 | MUST | 前端 write 行独立显示文件名、行数、耗时和状态；小写入默认展开，大写入收起；代码视图有单列行号和内部滚动。 |
| AC-05 | MUST | 无 `write` 的旧写入显示“写入内容未记录”，不显示编辑行的历史构建文案；预算省略有明确提示。 |
| AC-06 | MUST | 时间线日志使用 `relative` 容器，页面无因 `sr-only` 绝对定位产生的假空白；“回到最新”可从顶部滚到底部。 |
| AC-07 | MUST | 后端 `build`／`api`、`ruff`、前端测试/lint/typecheck/format/build、8765 走查和文档链接/导出通过。 |

## 验证

后端：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q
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

## 实现状态

2026-12-02：T-01～T-05 已实现，项目方验收通过。

- 宿主 `summarize_tool_write()`、trace/live 投影、OpenCode adapter 回查和 48k 预算已完成。
- 前端 write 行、代码视图、旧写入空态和日志 `relative` 修复已完成。
- 后端 `build` 195 项、`api` 257 项、`ruff` 通过；前端 419 项、lint、typecheck、format、build 通过。
- 8765 实测页面高度从 5,331 降到 1,363；`回到最新` 从 0 滚到 4,892；受控 fixture 展示 35 行代码，页面横向溢出 0。

## 证据

- 受控 fixture：`workbench/timeline-diff-20261202/`，使用真实 `fetch.py` 内容生成 `write` 预览；不启动模型。
- 截图：`write-demo-code.png`（代码视图）、`timeline-layout-fixed.png`（页面空白修复）。
- 项目方验收通过（2026-12-02）；确认空白、滚动和写入代码视图可用，live 构建保持“初始顶部、点回到最新后跟随”。
- 8765 走查：写代码视图展开、行号、长行/长代码滚动、旧写入空态、时间线页面高度和“回到最新”。
- 真实第二次构建 `build-4712f36458c2` 的 trace 产生于本切片之前，没有 `write` 字段；不回填，由受控 fixture 覆盖新视图。

## 风险与回滚

- 写入正文会增加 timeline payload；48k 总预算和单条 160 行／6000 字符上限必须保留。
- 写入代码可能含站点内容；本切片按现有 trace 边界只做 ANSI 清理和大小截断，不新增脱敏；局域网共享前复审。
- 代码视图不做语法着色；如果增加高亮，必须按需加载并验证体积。
- 回滚删除 `write` 字段和 `AgentWriteRow` 即可，不需要数据库迁移；旧 trace 继续走“写入内容未记录”。
