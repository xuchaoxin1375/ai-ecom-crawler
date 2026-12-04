---
title: Agent 时间线写入代码视图与滚动修复设计
document_type: design
status: verified
updated: 2026-12-02
---

# Agent 时间线写入代码视图与滚动修复设计

> 2026-12-04 更新：`write` 已升级为独立文件卡，显示文件名、`+N −0`、行号和精细 Shiki 高亮；主实现见[101](101-Agent时间线代码块分级与语法高亮设计.md)。本页保留首版的滚动修复和预览预算记录。

## 用途与边界

本页补两件操作员可见的问题：

- `write` 目前只有一条“工具”摘要，看不到写入的代码；需要文件行、行数和可展开的代码视图。
- 构建详情的 Agent 时间线下方出现大量空白，日志滚动和“回到最新”体验不完整；需要修正滚动容器和页面高度。

覆盖：

- `write` 的宿主侧有界代码预览、trace／live 投影和总量预算。
- 前端 `AgentWriteRow`／`AgentWriteView` 的摘要与代码视图。
- 时间线日志的 `relative` 容器、头部“回到最新”和页面高度。
- 测试、8765 走查和文档同步。

不覆盖：

- 完整文件查看器、编辑器、保存或运行。
- 引入新的语法高亮库；首版使用等宽字体和行号。
- 回填旧 trace 的写入正文。
- 改变构建状态机、验证、候选安装或导出。

## 数据契约

`BuildTimelineItem.write`：

```ts
interface ToolWrite {
  path: string;
  content: string;
  line_count: number;
  truncated: boolean;
  omitted?: boolean;
}
```

- `line_count` 是完整内容的行数；`content` 是截断后的预览。
- 单条上限：160 行、6000 字符、每行 300 字符；超出时 `truncated=true`。
- 整个 timeline 的写入预览预算为 48,000 字符；超出时从最旧的写入开始把 `content` 置空并标记 `omitted=true`，保留路径、行数和工具输出。
- 只处理 `write`；`edit`／`patch` 继续使用行级 `change`，`read` 不保留正文。

## 机制

```mermaid
flowchart TD
  A[write 工具 input] --> B[summarize_tool_write]
  B --> C[trace._tool_trace]
  B --> D[opencode_events live input]
  D --> E[adapter 回查 session part]
  C --> F[timeline]
  E --> F
  F --> G{写入预算 48k}
  G -->|超出| H[最旧 write 标记 omitted]
  G -->|未超出| I[保留 content]
  H --> J[AgentWriteRow]
  I --> J
  J --> K[AgentWriteView: 行号 + 代码]
```

## 前端

### 写入行

- `write` 从通用工具组拆出，显示“写入”、文件名、`N 行`、耗时和状态。
- 小写入（未截断且正文不超过 1200 字符）在智能展开下默认展开；大写入默认收起，点击展开代码视图。
- 旧 trace 没有 `write` 时显示“写入内容未记录，仅保留字符数和工具输出”，不再套用编辑行的“历史构建未记录编辑内容”。
- 预算省略时显示“写入内容已省略（时间线预算）”，仍保留入参和输出。

### 代码视图

- 文件头显示“代码”和 `N 行`；正文为等宽字体、单列行号、保留空行和空白。
- 外层 `max-h-[360px] overflow-auto`，长行横向滚动，不造成页面级横向溢出。
- 截断时显示“代码预览已截断；完整内容未写入时间线。”
- 2026-12-04 起按扩展名显示行号和精细 Shiki 高亮；未知扩展名回退纯文本 + 行号，见[101](101-Agent时间线代码块分级与语法高亮设计.md)。

## 布局与滚动修复

- 时间线里的屏幕阅读器标签使用 `position: absolute`；日志容器没有定位上下文时，这些元素把页面撑到数倍高度，形成“时间线下面大量空白”。
- 给新版和经典版日志容器加 `relative`，把绝对定位元素限制在滚动容器内；实测页面高度从 5,331 降到 1,401。
- 保留头部的“回到最新”按钮，点击把日志从顶部滚到底部；日志不再改变页面高度，按钮在正常页面滚动范围内可见。
- 页面级横向溢出保持 0；代码视图和长行只在内部滚动。

## 测试

- 宿主：`summarize_tool_write()` 的完整、截断、ANSI、非 write、缺少 content；trace 工具保留 `write`；live 事件和 adapter 回查；总量预算从最旧开始省略。
- 前端：write 行摘要、默认展开规则、代码行号、截断提示、旧写入空态、`relative` 日志容器（由 8765 走查覆盖）。
- 证据：受控 fixture 使用真实 `fetch.py` 内容生成 `write` 预览；不启动模型。

## 后续

- 如果真实构建的写入预览导致 timeline payload 过大，优先提高 `omitted` 的比例或改为按需懒加载；不直接取消上限。
- 语法着色已在 2026-12-04 由精细 Shiki 分包落地；没有复用 CodeMirror 逐行挂载，见[101](101-Agent时间线代码块分级与语法高亮设计.md)。

## 实现记录

2026-12-02 已实现，项目方验收通过：

- 宿主新增 `summarize_tool_write()`、trace/live `write` 投影、OpenCode adapter 回查和 48k 总量预算。
- 前端新增 `AgentWriteRow`／`AgentWriteView`，write 行显示行数并可展开带行号代码；旧写入和预算省略有明确空态。
- 时间线日志加 `relative`，页面高度恢复；头部“回到最新”保留并验证可滚到底部。
- 受控 fixture 用真实 `fetch.py` 展示 35 行代码；页面无横向溢出。
- 后端 `build` 195 项、`api` 257 项、`ruff`，前端 419 项、lint／typecheck／format／build 通过；8765 实测页面高度 5,331→1,363，“回到最新”0→4,892。
