---
title: Agent 时间线 Diff 与 Thinking 展示设计
document_type: design
status: verified
updated: 2026-12-04
---

# Agent 时间线 Diff 与 Thinking 展示设计

> 2026-12-04 更新：输入指令卡改为默认收起，点击卡片或“展开全部活动”展开；见[100](100-Agent时间线输入指令折叠与中文回复设计.md)。`write` 改为独立文件卡并显示行号／语法高亮；`edit`／`patch` 在保留增删语义的前提下叠加精细 Shiki 高亮，见[101](101-Agent时间线代码块分级与语法高亮设计.md)。新版时间线提供精简／标准／详细三档；低信号工具组头改为类别汇总，标准档长组前 8 条按需展开，折叠工具组、过程工具行和思考支持悬停预览，见[103](103-Agent时间线工具调用摘要与详细等级设计.md)。

## 用途与边界

本页定义构建详情和任务详情「Agent 活动」时间线的下一轮阅读体验：

- 把 `edit`／`patch` 从通用工具组中拆出，显示文件名、增删行数和行级 diff。
- Thinking 使用 Markdown 渲染并限高，默认采用智能展开。
- 新版时间线采用更接近 OpenCode WebUI 参考稿的紧凑转录节奏；经典版暂不改变默认展开策略。

覆盖：

- `BuildTimelineItem` 的 `change` 数据契约和旧构建兼容。
- 宿主侧 diff 生成、截断、ANSI 清理和 trace/live 投影。
- 前端 Edit 行、Diff 渲染、分组和智能展开。
- 测试、8765 走查和文档同步。

不覆盖：

- 词级 diff、diff 合并算法、文本编辑器或完整文件查看器。
- 新增前端 diff 库、独立 diff 页面或 sidecar 懒加载 API。
- 改变构建状态机、审批、验证、规则安装、导出和任务控制。
- 回填旧构建的编辑内容；旧 trace 只有字符数时明确显示未记录。
- 在 diff 上新增一套脱敏规则；本切片只做 ANSI 清理和大小截断。

## 与现有设计的关系

- [46 构建会话时间线设计](46-构建会话时间线设计.md) 的转录式紧凑行、工具分级和状态行继续有效；本页只把 `edit`／`patch` 从“首期不画 diff”升级为行级 diff。
- [70 采集 Agent 活动时间线统一设计](70-采集Agent活动时间线统一设计.md) 的 shadcn/ui AI Elements `Trace` 原语不变。
- [83 Agent 对话时间线与输入提示词设计](83-Agent对话时间线与输入提示词设计.md) 的对话式布局、提示词卡和 Streamdown 不变；本页修订新版时间线的默认展开策略。
- [79 Agent 活动时间线多轮对话与规则迭代设计](79-Agent活动时间线多轮对话与规则迭代设计.md) 的 turn 分组继续有效；diff 只影响 turn 内部的行渲染。

## 现状与问题

### 当前数据不足

`app/src/ecom_crawler/harness/trace.py` 的 `_tool_input()` 对 `oldString`／`newString` 只保留字符数：

```python
result[f"{key}_chars"] = len(str(input_value[key] or ""))
```

因此前端拿到的是：

```json
{
  "path": ".../out/plan/rule.yaml",
  "newString_chars": 864,
  "oldString_chars": 561
}
```

没有编辑前后的正文，无法计算或渲染 diff。

### 当前 UI 过密

- 连续工具调用被合并为「工具活动 N 次」，`edit` 也被藏在组内。
- 工具行动词只有“写入”，文件名和增删行数不突出。
- 思考正文是纯文本、默认全部展开；真实构建里思考、read 输出和构建简报会占满页面。
- 新版时间线虽然按 turn 分组，但内部仍是高密度展开行。

### 与现有文档的冲突

- `docs/46` 原决策是“首期不画 diff”。
- `docs/83` 原决策是“默认全部展开”。

本页只在新版时间线修订这两点；经典版保留原行为，避免一次改动同时影响两套体验。

## 决策摘要

| 决策 | 结论 |
| --- | --- |
| Diff 来源 | `edit`／`patch` 的 `oldString`／`newString`，宿主用 Python 标准库 `difflib` 计算 |
| Diff 传输 | 内嵌在 `/api/builds/{id}/messages` 的 `timeline[].change`，不新增 sidecar API |
| Diff 脱敏 | 本切片不新增脱敏；只做 ANSI 清理、行长和总量截断；后续可复用现有 `_redact` |
| 旧构建 | 没有 `change` 时显示“历史构建未记录编辑内容”，不伪造 diff |
| Edit 行 | `edit`／`patch` 独立成行；`write` 使用独立文件卡，不做正文 diff |
| 工具分组 | `read`／`grep`／`glob`／`shell`／`webfetch` 继续分组；文件编辑拆出；组头显示类别汇总，标准档最多 8 行 |
| Thinking | 使用 `AgentMarkdown`（Streamdown）渲染，正文限高滚动；收起时显示首行预览 |
| 默认展开 | 新版提供精简／标准／详细三档，默认标准；经典版保持全部展开／收起 |
| 前端依赖 | 不新增 diff 库；保留自有 `AgentDiff`，L2 高亮使用精细 Shiki 分包 |

## 数据契约

### `BuildTimelineItem.change`

```ts
type DiffLineType = "context" | "add" | "remove";

interface DiffLine {
  type: DiffLineType;
  old_line: number | null;
  new_line: number | null;
  text: string;
}

interface DiffHunk {
  header: string;
  lines: DiffLine[];
}

interface ToolChange {
  path: string;
  additions: number;
  deletions: number;
  hunks: DiffHunk[];
  truncated: boolean;
}
```

`BuildTimelineItem` 增加可选字段：

```ts
change?: ToolChange;
```

示例：

```json
{
  "kind": "tool",
  "name": "edit",
  "status": "completed",
  "created_at": "2026-12-02T00:16:00Z",
  "input": {
    "path": ".../out/plan/rule.yaml",
    "newString_chars": 864,
    "oldString_chars": 561
  },
  "change": {
    "path": ".../out/plan/rule.yaml",
    "additions": 15,
    "deletions": 15,
    "hunks": [
      {
        "header": "@@ -10,7 +10,7 @@",
        "lines": [
          {"type": "context", "old_line": 10, "new_line": 10, "text": "..."},
          {"type": "remove", "old_line": 11, "new_line": null, "text": "..."},
          {"type": "add", "old_line": null, "new_line": 11, "text": "..."}
        ]
      }
    ],
    "truncated": false
  }
}
```

### 字段语义

| 字段 | 语义 |
| --- | --- |
| `path` | 工具输入中的 `filePath` 或 `path`；前端只显示 basename，完整路径放 `title` |
| `additions` | 完整 diff 的新增行数，不因截断而改变 |
| `deletions` | 完整 diff 的删除行数，不因截断而改变 |
| `hunks` | 有界、按原顺序保留的 hunk；可能少于完整 diff |
| `truncated` | 任一大小限制触发时为 `true` |
| `change` 缺失 | 旧构建、非编辑工具、缺少 old/new 或无法解析 |

### 限制

宿主侧统一常量，建议首版：

| 常量 | 建议值 | 作用 |
| --- | --- | --- |
| `CHANGE_MAX_LINES` | 120 | 单个 change 最多保留的 diff 行 |
| `CHANGE_MAX_CHARS` | 16,000 | 单个 change 最多保留的字符 |
| `CHANGE_MAX_HUNKS` | 6 | 单个 change 最多保留的 hunk |
| `CHANGE_MAX_LINE_CHARS` | 300 | 单行最多显示的字符 |
| `CHANGE_CONTEXT_LINES` | 3 | `unified_diff` 的上下文行 |
| `TIMELINE_CHANGE_BUDGET` | 96,000 | 单次 timeline 所有 change 的总字符预算 |

超过单 change 限制时保留前面的 hunk／行并标记 `truncated=true`。超过 timeline 总预算时，从最旧的 change 开始降级为 `change` 缺失或只保留 `additions`／`deletions` 摘要；具体降级方式在实现时固定并写测试。

## 宿主机制

```mermaid
sequenceDiagram
    autonumber
    participant OC as OpenCode 事件
    participant NE as opencode_events.normalize
    participant TR as trace.summarize_tool_change
    participant BM as builds timeline 投影
    participant API as /messages 或 SSE
    participant UI as Agent 时间线
    OC->>NE: session.tool.input.ended(input)
    NE->>TR: edit input(oldString,newString)
    TR-->>NE: change(path, counts, hunks)
    NE-->>BM: HarnessEvent.data.change
    BM-->>API: timeline[].change
    API-->>UI: change
    UI->>UI: AgentChangeRow + AgentDiff
```

### Diff 生成

在 `app/src/ecom_crawler/harness/trace.py` 增加：

```python
def summarize_tool_change(
    tool_name: Any, input_value: Any
) -> dict[str, Any] | None:
    """Return a bounded line diff for edit/patch tool input."""
```

规则：

- 只处理工具名包含 `edit` 或 `patch` 的调用；`write` 暂不生成正文 diff。
- 接受 `oldString`／`newString` 和 `old_string`／`new_string` 两种键。
- 用 `difflib.unified_diff(old.splitlines(), new.splitlines(), n=3, lineterm="")`。
- 行号从 unified diff 的 `@@` 头解析；同时保留 `context`、`add`、`remove` 三类行。
- `additions`／`deletions` 用完整 diff 统计，再截断 `hunks`。
- 每行应用 `strip_ansi`，再按 `CHANGE_MAX_LINE_CHARS` 截断。
- 缺少 `path`、`oldString` 或 `newString` 返回 `None`。
- 输入是 JSON 字符串时先尝试解析；解析失败返回 `None`。
- 不读取工作区文件，不根据最终文件反推旧内容。

### 事件与 trace 投影

- `app/src/ecom_crawler/harness/opencode_events.py`：
  - `session.tool.called`、`session.tool.input.started`、`session.tool.input.ended` 的 `_summary()` 增加 `change`。
  - 继续保留 `summarize_tool_input()` 的现有脱敏／字符数输出；`change` 是新增字段，不替换 `input`。
- `app/src/ecom_crawler/harness/trace.py`：
  - `_tool_trace()` 增加 `"change": summarize_tool_change(name, state.get("input"))`。
  - `out/trace.json` 的工具条目因此可在构建结束后继续显示 diff。
- `app/src/ecom_crawler/builds.py`：
  - `_trace_timeline()` 把 `item.get("change")` 复制到 timeline entry。
  - `_live_timeline()` 在 `tool_started`、`tool_input`、`tool_finished` 合并 `data["change"]`。
  - `_apply_change_budget()` 从最旧的 change 开始降级：先清空 `hunks` 并标记 `truncated`，仍超预算时移除 `change`；`TIMELINE_CHANGE_BUDGET=96_000`，现有 `TIMELINE_LIMIT=200` 不变。

### 安全与隐私决定

按本轮选择，diff 不新增脱敏层，直接显示工作区代码片段。具体边界：

- `change` 只保存 diff，不保存完整文件、完整 `oldString`／`newString`。
- 仍执行 ANSI 清理和大小截断。
- 现有 `_redact` 仍作用于工具输出、消息和提示词，不改变。
- diff 只用于本机单用户构建复盘；如果后续启用局域网多用户、对外分享或把 trace 作为外部证据分发，先评估是否对 diff 行复用 `_redact`。
- 若某行形如密钥、Cookie 或 token，diff 可能原样显示；这是本切片的显式取舍，不是遗漏。

## 前端设计

### Edit 行

新增 `AgentChangeRow`（可放在 `AgentActivityRows.tsx` 或独立 `AgentChangeRow.tsx`）：

```text
✎ 编辑 rule.yaml   +15 −15   ✓  1.2 s
```

- 动词：`edit`／`patch` 显示“编辑”，`write` 显示“写入”。
- 文件：显示 basename；完整路径放 `title`，提供“复制路径”按钮。
- 增删：`+15 −15`；颜色只作辅助，文本和符号同时存在。
- 状态：沿用 `AgentStatusIcon`；失败自动展开。
- 耗时：沿用 `formatTimelineDuration`。
- 没有 `change` 时退回普通 `AgentToolRow`，显示“历史构建未记录编辑内容”或现有入参/输出详情。

### Diff 渲染

新增 `AgentDiff` 组件：

- 外层 `max-h-80 overflow-auto`，支持横向滚动，不让页面横向溢出。
- 每个 hunk 显示 `@@ ... @@` 头。
- 每行单列行号：删除行显示旧行号，新增和上下文行显示新行号；再显示 `+`／`−`／空格和文本。
- `add` 使用 `bg-success-soft` + `text-success`；`remove` 使用 `bg-danger-soft` + `text-danger`；`context` 使用 muted。
- 行文本 `whitespace-pre`，长行在 diff 容器内横向滚动。
- `truncated=true` 时在底部显示“diff 已截断，仅显示前 N 行／hunk”。
- 容器加 `role="group"` 和 `aria-label`，例如“rule.yaml 的变更，新增 15 行，删除 15 行”。

### Thinking

`AgentReasoningRow` 调整：

- 正文改用 `AgentMarkdown`（Streamdown），保留段落、行内代码和代码块。
- 正文外层 `max-h-[360px] overflow-auto`。
- 标题显示“思考”／“正在思考”、时间和字符数。
- 默认展开由智能展开策略决定。

### 分组

修改 `app/frontend/src/features/sites/buildTimelineModel.ts`：

- `isFileEditTool(name)`：匹配 `edit`／`patch`／`write`。
- `groupBuildTimeline()` 在文件编辑工具前后 flush，使编辑独立成行。
- `toolVerb()`：`edit`／`patch` → “编辑”，`write` → “写入”。
- 低信号工具继续按连续调用分组。

### 智能展开

新版时间线（`AgentConversationNext`）使用智能展开；经典版（`AgentActivityTimeline`）其他行保持现有全部展开。2026-12-04 起，两个版本的输入指令卡都默认收起。

| 内容 | 默认 |
| --- | --- |
| 最新一条 Thinking | 展开 |
| 旧 Thinking | 收起 |
| 小 diff（≤20 行） | 展开 |
| 大 diff（>20 行或 >2 hunk） | 收起 |
| 失败工具 | 展开 |
| 运行中工具组 | 展开 |
| 低信号工具组 | 收起 |
| 用户／修复／重写／补充指令 | 收起，点击卡片展开；全局展开可打开 |
| 构建简报 | 收起，保留标题和字数 |

`expandAll` 按钮仍可覆盖默认值；用户手动展开后不因新事件自动收起。切换经典版/新版不丢失构建数据。

## 旧数据与兼容

- 旧构建的 trace 没有 `change`：Edit 行显示“历史构建未记录编辑内容”，仍可查看现有入参字符数和输出。
- 旧 trace 的 `input` 仍是 `newString_chars`／`oldString_chars`，不重新解析。
- 新字段全部可选，不需要 SQLite 迁移或 API 版本升级。
- 回滚时删除 `change` 字段和 diff 组件即可；旧前端忽略新字段。

## 任务拆分

| 任务 | 允许修改 | 完成判据 |
| --- | --- | --- |
| T-01 Diff 提取 | `app/src/ecom_crawler/harness/trace.py`、`app/tests/test_trace.py` | edit/patch old/new 能生成结构化 diff；缺失、截断、ANSI、旧形状有测试 |
| T-02 事件与投影 | `app/src/ecom_crawler/harness/opencode_events.py`、`app/src/ecom_crawler/builds.py`、`app/tests/test_harness.py`、`app/tests/test_builds.py` | live 和 trace timeline 都带 `change`；总预算和旧构建无字段稳定 |
| T-03 前端类型与模型 | `app/frontend/src/lib/api.ts`、`features/sites/buildTimelineModel.ts` 及测试 | `ToolChange` 类型、编辑拆组、动词和摘要测试通过 |
| T-04 Diff 行 | `app/frontend/src/features/activity/AgentChangeRow.tsx`（或 `AgentActivityRows.tsx`）、测试 | 文件名、增删行数、状态、耗时、diff 行号和截断提示正确 |
| T-05 Thinking 与智能展开 | `AgentActivityRows.tsx`、`AgentConversationNext.tsx`、测试 | 新版智能展开；经典版不变；Thinking Markdown 限高 |
| T-06 回归与证据 | 前端测试、8765、文档 | 后端 `build`／`api`、`ruff`、前端测试/lint/typecheck/format/build、真实构建走查 |

## 验收条件

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | edit/patch 的 `change.path`、`additions`、`deletions`、`hunks`、`truncated` 正确；`additions`／`deletions` 是完整计数。 |
| AC-02 | MUST | 缺少 old/new、旧 trace、非编辑工具时不生成 `change`；旧构建页面有明确说明，不伪造 diff。 |
| AC-03 | MUST | 新版时间线中 edit/patch 独立成行，显示 basename、`+N −N`、状态和耗时；低信号工具仍分组。 |
| AC-04 | MUST | diff 显示行号、`+`／`−`／上下文、截断提示；长行和长 diff 不导致页面级横向溢出。 |
| AC-05 | MUST | 新版时间线最新 Thinking 展开、旧 Thinking 收起；小 diff 展开、大 diff 收起；失败和运行中展开；经典版保持原行为。 |
| AC-06 | MUST | Thinking 使用 Markdown 渲染，正文限高滚动；代码块和行内代码可读。 |
| AC-07 | MUST | `_redact` 现有行为不变；diff 只做 ANSI 清理和大小截断；文档明确这是本切片取舍。 |
| AC-08 | MUST | 后端 `build`／`api`、`ruff`、前端测试、lint、typecheck、format、build 通过；有真实构建或受控 fixture 的 8765 走查证据。 |

## 测试清单

后端：

- `test_trace.py`：新增、删除、上下文、空 old/new、JSON 字符串、ANSI、超长行、超多 hunk、旧 `_chars` 输入。
- `test_harness.py`：`normalize_event` 对 `session.tool.input.ended` 产生 `change`；非 edit 不产生。
- `test_builds.py`：`_trace_timeline` 和 `_live_timeline` 保留 `change`；总预算降级；旧 trace 无字段。

前端：

- `buildTimelineModel.test.ts`：编辑拆组、动词、小 diff 判定、change 路径。
- `AgentConversationNext.test.tsx`：智能展开、手动展开保持、失败自动展开、Edit 行号／截断、Thinking Markdown 限高和 live 状态。
- `AgentActivityTimeline.test.tsx`：经典版仍全部展开；旧构建无 change 时显示“未记录”回退。
- 真实构建详情入口由 8765 走查覆盖；不新增仅重复入口断言的组件测试。

8765：

- 用一条包含 edit 的构建记录（真实构建或受控 fixture）走查：Edit 行、diff、长行横向滚动、旧构建空态、失败自动展开、390 窄屏。
- 不启动真实模型，除非已有可用构建。

## 非目标

- 不做词级或字符级 diff。
- 不做 diff 侧边文件、完整文件查看器或编辑能力。
- 不引入前端 diff 库。
- 不把 `write` 的完整内容做成 diff；后续可基于文件快照另立设计。
- 不改变构建状态机、审批、验证、规则安装、导出和任务控制。
- 不改变 classic 时间线默认展开。
- 不回填旧构建编辑内容。

## 风险与复审

- **diff 体积**：如果真实构建的 `timeline` payload 超过可接受范围，升级为 sidecar 懒加载或只保留摘要。
- **代码泄露**：本切片明确不做额外脱敏；启用局域网共享、多用户或外部分发前必须复审。
- **diff 可读性**：超长行、压缩代码和 JSON 单行可能难读；用横向滚动、行长截断和 hunk 折叠处理。
- **旧构建体验**：旧 trace 无 diff，用户可能误以为功能坏了；空态文案必须明确“历史构建未记录”。
- **智能展开争议**：如果用户仍希望默认全部展开，保留 `expandAll` 覆盖并提供设置入口；不强制改变经典版。

## 实现记录

2026-12-02 已按本页实现，项目方验收通过：

- 宿主：`trace.summarize_tool_change()` 生成有界行级 diff；`opencode_events` 的 tool 事件携带 `change`；`trace._tool_trace()`、`_trace_timeline()`、`_live_timeline()` 保留 `change`；timeline 总预算按最旧优先降级。
- 前端：`BuildTimelineItem.change` 类型；`edit`／`patch`／`write` 从工具组拆出；`AgentChangeRow` + `AgentDiff` 显示文件名、`+N −N`、单列行号、`+`／`−`、截断提示和复制路径；无 `change` 的旧构建显示“历史构建未记录编辑内容”。
- 体验：新版 `AgentConversationNext` 默认智能展开（最新思考、小 diff、失败和运行中展开；旧思考、大 diff、低信号工具组收起），顶部“展开全部／收起全部”仍可覆盖；经典版保持全部展开；Thinking 使用 `AgentMarkdown` 并限高 `360px`。
- 校验：后端 `build` 183 项、`api` 251 项、ruff 通过；前端 416 项测试、lint、typecheck、format、build 通过。
- 受控 fixture 走查：`C:\repos\ai-ecom-crawler-evidence\workbench\timeline-diff-20261202\`，包含 API 响应、桌面小 diff／大 diff、长行横向滚动、390 窄屏截图。最小演示构建 `build-timeline-diff-demo` 只含一条指令、两条思考、一次读取和两次 edit，便于直接看 diff；另一份 fixture 复制自 `build-9ab87f718a95` 并补写合成 `change`，不是生产数据。
- 真实入参回放：只读读取 `build-9ab87f718a95` 的 OpenCode 会话库，取 8 次 edit 的完整 `oldString`／`newString`（与 trace 中 `oldString_chars`／`newString_chars` 一一对应），经 `summarize_tool_change()` 生成 8 个有效 `change`；其中一次新增行 301 字符触发行长截断，失败状态的 edit 也能生成 diff。证据 `real-session-edits.json`。该回放只用于验证真实入参形状，未回填生产 trace。
- 旧构建 `build-9ab87f718a95` 的真实 trace 只有 `oldString_chars`／`newString_chars`，页面按设计显示“未记录”，不回填。

## 实时事件补齐（2026-12-02 修复）

真实 OpenCode 事件顺序暴露了两个问题，均已修复：

- `session.tool.input.started` 先到且带真实工具名，`session.tool.called`、`session.tool.input.ended`、`session.tool.success` 只带 `call_...`。`_live_timeline` 现在按 `call_id` 缓存先到的名字/输入/变更，`tool_started` 到达时合并；没有真实名字时按输入形状推断 `read`／`write`／`edit`／`shell` 等。
- `session.tool.input.ended` 的输入可能已摘要为 `oldString_chars`／`newString_chars`，实时事件拿不到完整 diff。OpenCode adapter 在 `edit`／`patch` 的 `tool_finished` 后回查 session message part，取完整输入并补 `change`；回查失败只保留摘要，不阻塞构建，trace 仍是最终权威。

测试覆盖真实事件顺序、摘要输入不覆盖已到达的真实名字，以及回查失败的非致命路径；`build` 188 项、`api` 257 项和 `ruff` 通过。第二次真实构建 `build-4712f36458c2` 的 `session.ndjson` 已出现 `write`／`shell`／`execute` 真实名字，`edit` 事件带 `change`；trace 回放有 14 个 edit diff，页面显示“写入／编辑／命令”，`execute` 显示为“执行 Code Mode”。

## 后续

- 2026-12-02 项目方确认新版时间线验收通过后，[85](85-Agent时间线新版转正设计.md) 把新版设为默认并保留经典版切换；本页的实现和 AC 不变。
- [87](87-Agent时间线写入代码视图设计.md) 为 `write` 增加有界代码视图，并修复时间线页面的假空白与滚动。

## 参考

- [46 构建会话时间线设计](46-构建会话时间线设计.md)
- [70 采集 Agent 活动时间线统一设计](70-采集Agent活动时间线统一设计.md)
- [83 Agent 对话时间线与输入提示词设计](83-Agent对话时间线与输入提示词设计.md)
- [SPEC-83](specs/SPEC-83.md)
- 用户提供的 OpenCode WebUI 参考稿（Thinking、Edit、inline diff）
