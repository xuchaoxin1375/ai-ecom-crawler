---
title: Agent 时间线 Diff 与 Thinking 展示
spec_id: SPEC-84
document_type: spec
status: verified
owner: OpenCode
design: ../84-Agent时间线Diff与Thinking展示设计.md
updated: 2026-12-02
---

# SPEC-84：Agent 时间线 Diff 与 Thinking 展示

## 目标

让新版 Agent 时间线接近 OpenCode WebUI 参考稿的阅读节奏：

- `edit`／`patch` 独立成行，显示文件名、`+N -N`、状态和行级 diff。
- Thinking 使用 Markdown 渲染并限高，新版默认智能展开。
- 低信号工具继续分组，失败和运行中保持展开。
- 旧构建没有 diff 时明确说明，不伪造内容。

## 非目标

- 不做词级 diff、完整文件查看器或应用内编辑。
- 不新增前端 diff 库或 sidecar diff API。
- 不改变构建状态机、审批、验证、规则安装、导出和任务控制。
- 不改变经典版时间线的默认展开。
- 不回填旧构建的编辑内容。
- 不新增 diff 脱敏规则；本切片只做 ANSI 清理和大小截断。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 Diff 提取 | OpenCode | `app/src/ecom_crawler/harness/trace.py`、`app/tests/test_trace.py` | 现有 `_tool_input` 脱敏输出 | 无 | `summarize_tool_change()` 能把 edit/patch 的 old/new 转成结构化 hunk；缺失、截断、ANSI、旧形状有测试 |
| T-02 事件与投影 | OpenCode | `app/src/ecom_crawler/harness/opencode_events.py`、`app/src/ecom_crawler/builds.py`、`app/tests/test_harness.py`、`app/tests/test_builds.py` | 构建状态机和 trace 总结构 | T-01 | live timeline 和 trace timeline 都带 `change`；旧 trace 无字段；总预算降级稳定 |
| T-03 前端类型与分组 | OpenCode | `app/frontend/src/lib/api.ts`、`app/frontend/src/features/sites/buildTimelineModel.ts`、对应测试 | 现有 `DataTable` 和构建详情其他区域 | T-02 | `ToolChange` 类型；edit/patch 拆组；`toolVerb` 编辑/写入分开；摘要测试通过 |
| T-04 Edit 行与 Diff | OpenCode | `app/frontend/src/features/activity/AgentActivityRows.tsx`（可新增 `AgentChangeRow.tsx`、`AgentDiff.tsx`）、对应测试 | 普通工具行和 Trace 原语 | T-03 | 文件名、增删数、状态、耗时、行号、截断和失败展开正确；长 diff 不溢出页面 |
| T-05 Thinking 与智能展开 | OpenCode | `AgentActivityRows.tsx`、`AgentConversationNext.tsx`、对应测试 | 经典版 `AgentActivityTimeline` 默认行为 | T-04 | 新版最新 Thinking 展开、旧 Thinking 收起；小 diff 展开、大 diff 收起；Markdown 限高 |
| T-06 回归与证据 | OpenCode | `app/tests/`、`app/frontend/src/`、`docs/specs/`、`docs/15-交接.md` | 真实模型调用 | T-01～T-05 | 后端 `build`／`api`、`ruff`、前端测试/lint/typecheck/format/build、8765 走查和文档检查通过 |

共享文件只由协调者更新；本切片不修改构建运行时和 Harness 契约。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | edit/patch 的 `change.path`、`additions`、`deletions`、`hunks`、`truncated` 正确；增删计数是完整 diff 的计数。 |
| AC-02 | MUST | 缺少 old/new、旧 trace、非编辑工具不生成 `change`；旧构建页面显示“历史构建未记录编辑内容”，不伪造 diff。 |
| AC-03 | MUST | 新版时间线中 edit/patch 独立成行，显示 basename、`+N -N`、状态和耗时；read/grep/glob/shell/webfetch 仍分组。 |
| AC-04 | MUST | Diff 显示单列行号（删除用旧行号，新增/上下文用新行号）、`+`／`-`／上下文和截断提示；长行和长 diff 在容器内滚动，不造成页面级横向溢出。 |
| AC-05 | MUST | 新版时间线最新 Thinking 展开、旧 Thinking 收起；小 diff 展开、大 diff 收起；失败和运行中展开；经典版保持原行为。 |
| AC-06 | MUST | Thinking 使用 Markdown 渲染，正文限高滚动；行内代码和代码块可读。 |
| AC-07 | MUST | 现有 `_redact` 对工具输出和消息的行为不变；diff 只做 ANSI 清理和大小截断；文档写明本切片取舍。 |
| AC-08 | MUST | 后端 `build`／`api`、`ruff`、前端测试、lint、typecheck、format、build 通过；有真实构建或受控 fixture 的 8765 走查证据。 |

## 实施要点

### Diff 结构

- `ToolChange`：`path`、`additions`、`deletions`、`hunks`、`truncated`。
- 每个 hunk：`header`、`lines`；每行有 `type`、`old_line`、`new_line`、`text`。
- 计数来自完整 diff；内容按设计文档的限制截断。
- 只处理 `edit`／`patch`；`write` 首版只保留摘要。

### 宿主

- `trace.summarize_tool_change()` 是唯一 diff 生成入口，`opencode_events` 和 `_tool_trace` 共用。
- `_live_timeline` 在 `tool_started`、`tool_input`、`tool_finished` 合并 `change`。
- `_trace_timeline` 复制 `change`；旧 trace 没有时省略。
- 不新增 API 和数据库字段。

### 前端

- `AgentChangeRow` 负责 Edit 摘要行；`AgentDiff` 负责 hunk 和 diff 行。
- `buildTimelineModel` 在文件编辑工具前后 flush，避免被“工具活动”组吞掉。
- `AgentConversationNext` 传入智能展开模式；`AgentActivityTimeline` 保持全部展开。
- Thinking 使用 `AgentMarkdown`，正文 `max-h` 滚动。
- Diff 使用现有语义令牌：`success-soft`、`danger-soft`、`surface-muted`；不引入第二套颜色。

### 兼容与回滚

- 新字段全部可选；旧前端忽略 `change`。
- 旧构建无 diff，显示明确空态。
- 回滚删除 `change` 字段和 diff 组件即可；不需要数据库迁移。

## 实现状态

2026-12-02：T-01～T-05 已实现，项目方验收通过。

- 后端 `summarize_tool_change()`、事件 `change`、trace／live timeline 投影和总预算降级已完成。
- 前端 `ToolChange` 类型、编辑拆组、`AgentChangeRow`／`AgentDiff`、Thinking Markdown 限高、新版智能展开已完成；经典版未改变。
- 受控 fixture 走查证据在仓库外 `workbench/timeline-diff-20261202/`；fixture 复制自 `build-9ab87f718a95` 并补写合成 diff，不是生产数据。
- 另用 `build-9ab87f718a95` 的 OpenCode 会话库只读回放 8 次真实 edit 入参，均生成有效 `change`，其中一条 301 字符行触发截断；证据 `real-session-edits.json`，未回填生产 trace。
- 项目方确认单列行号 diff 视图通过；实现提交 `e163500`，已推送 `exp/framework-compare`。
- 2026-12-02 修复实时事件：先到的 `tool_input.started` 名字按 `call_id` 缓存；`edit`／`patch` 完成后由 OpenCode adapter 回查 session message part 补全 `change`，回查失败不阻塞构建。
- 旧构建没有 `change`，页面显示“历史构建未记录编辑内容”，不伪造 diff。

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

- 证据记录在仓库外 `workbench/timeline-diff-20261202/`：至少包含 diff API 响应、Edit 行截图、长 diff 折叠、旧构建空态、390 窄屏和测试命令摘要。
- 8765 走查使用包含 edit 的构建记录；没有可用记录时使用受控 fixture，并明确标注不是生产数据。
- 不启动真实模型，除非已有可用构建记录。

## 风险

- diff 体积超过 timeline 预算时，必须降级为摘要；不能无界增长。
- 本切片不做 diff 脱敏；启用局域网共享、多用户或外部分发前必须复审。
- 智能展开只在新版生效，避免同时改变经典版用户习惯。
- 旧构建没有 diff，空态文案必须清楚区分“未记录”和“读取失败”。
