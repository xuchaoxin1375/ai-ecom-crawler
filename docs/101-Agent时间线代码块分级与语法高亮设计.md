---
title: Agent 时间线代码块分级与语法高亮
document_type: design-brief
status: accepted
updated: 2026-12-04
---

# Agent 时间线代码块分级与语法高亮

## 用途与边界

本页定义 Agent 时间线里“代码应该显示到什么程度”的统一标准，并落地 Markdown 围栏、`write` 和 `edit`／`patch` 的语法高亮。

覆盖：

- 代码块显示等级 L0／L1／L2／L3 和差异视图 D 的定义与适用场合。
- Markdown 围栏代码的行号、语言标识、Shiki 高亮和复制。
- `write` 的文件头、`+N −0`、行号和语法高亮。
- `edit`／`patch` 在保留增删语义的前提下叠加语法高亮。
- 精细分包、按需加载语言、失败回退和体积记录。

不覆盖：

- 完整源码查看器 `CodeViewer` 的查找、折叠、换行、主题和格式化，继续按[源码工作区设计参考](81-源码工作区设计参考.md)执行。
- 工具入参／输出行内高亮；它们仍是 L0 预览，通过“查看源码”打开 L3。
- 代码执行、编辑、保存、虚拟列表或跨 hunk 的完整语法分析。
- 历史 trace 回填；缺少 `write`／`change` 的旧构建保持现有空态。
- 全局深色模式；L2 当前使用 Shiki 的浅色 token。

## 分级标准

代码块按“读者要完成什么”分级，不按组件或页面分级。层级是能力上限，不是所有场合都必须用满。

| 层级 | 适用场合 | 必备能力 | 明确不做 |
| --- | --- | --- | --- |
| L0 纯文本 | 未知语言、行内代码、工具输出、日志、错误文本 | 等宽、保留空白、复制、内部滚动 | 行号、语法高亮、猜语言 |
| L1 行号 | 多行代码但语言未知或不在白名单；无法识别扩展名的 `write` | L0 + 行号 | 语法高亮 |
| L2 高亮代码 | 语言明确的 Markdown 围栏；已知扩展名的 `write` 文件 | L1 + 语言标识 + Shiki 高亮 + 复制 + 限高／折叠 | 查找、折叠、格式化等编辑器能力 |
| L3 完整源码 | 规则 YAML、属性 JSON、HTML 源码、事件 JSON、工具源码弹窗 | L2 + CodeMirror 查找／折叠／换行／主题／格式化（适用时）+ 懒加载 | 在时间线每个展开行挂编辑器 |
| D 差异视图 | `edit`／`patch` | 行号 + 增删标记和底色 + hunk 头；可叠加 L2 高亮 | 伪装成完整文件；高亮不得盖过增删语义 |

### 场合映射

| 场合 | 层级 | 入口与行为 |
| --- | --- | --- |
| 助手文本、思考、输入指令、构建简报中的围栏代码 | L2；语言缺失或未知为 L1 | `AgentMarkdown` + Streamdown；块级代码有行号，行内代码为 L0 |
| `write` 文件预览 | 已知扩展名 L2，未知 L1 | `AgentWriteView` 复用 `AgentCodeBlock` 文件卡；文件名、`+N`、`−0`、行数、复制、截断提示 |
| `edit`／`patch` | D | `AgentDiff`；保留 hunk 头、行号、`+／−` 和增删底色，再叠加语法色 |
| 工具入参／输出 | L0 | 纯文本预览；“查看源码”打开 L3 |
| 规则 YAML、属性 JSON、HTML、事件 JSON | L3 | `CodeViewer`；查找、折叠、换行、主题、格式化 |
| 普通日志、未知格式 | L0 | 等宽纯文本；不猜语言 |

### 硬规则

- 块级代码默认显示行号；行内代码不显示行号。
- 语言只从围栏信息或文件扩展名判断，不从正文猜。
- L2 只在语言已知且在白名单内时启用；否则回退 L1。
- L3 只通过显式“查看源码”或专用源码视图打开，不内联到每个时间线行。
- D 的行号和增删语义优先于语法色；语法高亮不得改变 `+／−` 和底色。
- 同一层在不同页面使用同一套字体、行号、复制和回退行为，不按页面另做一套。
- 高亮器统一使用一套 Shiki；不再引入 Prism、highlight.js 或第三套 token 规则。

```mermaid
flowchart TD
  A["代码内容"] --> B{"语言已知?"}
  B -->|否| L1["L1 行号<br>纯文本"]
  B -->|是| C{"场合"}
  C -->|Markdown 围栏 / write| L2["L2 高亮代码<br>行号 + Shiki + 复制"]
  C -->|edit / patch| D["D 差异视图<br>增删语义 + 高亮"]
  C -->|完整源码弹窗| L3["L3 CodeViewer<br>查找 / 折叠 / 格式化"]
  A -->|行内或工具输出| L0["L0 纯文本<br>无行号 / 无高亮"]
```

## 实现

### 组件与职责

| 组件／模块 | 职责 |
| --- | --- |
| `AgentMarkdown` | Streamdown 包装；块级代码默认行号；检测到围栏后才加载代码插件 |
| `AgentCodeBlock` | 时间线文件卡 L1／L2；文件名、`+N −0`、行号、复制、截断提示、内部滚动 |
| `AgentDiff`／`AgentDiffHunk` | D 视图；保留 hunk 和增删行，按 hunk 对旧／新序列着色 |
| `CodeTokens` | 将 Shiki token 渲染为行内 `span`，不影响复制原文 |
| `agentCodePlugin` | 精细 Shiki 高亮器；按需创建 highlighter，按语言懒加载 |
| `CodeViewer` | L3 不变；仍由 CodeMirror 提供完整源码能力 |

```mermaid
flowchart LR
  M["Markdown 围栏"] --> A["AgentMarkdown"]
  W["write"] --> B["AgentCodeBlock"]
  E["edit / patch"] --> C["AgentDiffHunk"]
  A --> P["agentCodePlugin<br>Shiki 精细分包"]
  B --> P
  C --> P
  P --> T["按语言懒加载<br>yaml / python / tsx ..."]
  P -->|失败或未知语言| F["L1 纯文本 + 行号"]
  S["完整源码"] --> V["CodeViewer / CodeMirror"]
```

### Markdown 围栏

- `AgentMarkdown` 只保留一个渲染入口；块级代码使用 Streamdown 自带的行号、语言头和复制／下载。
- 代码插件在文本出现 ```` ``` ```` 或 `~~~` 时才加载；插件到达前先显示纯文本 + 行号，到达后升级为高亮，不改变布局。
- 围栏语言缺失或未知时，Streamdown 仍显示行号和复制；不猜语言。
- 代码块最大高度 360px；长行在块内横向滚动，不撑页面。
- 行内代码继续使用 Streamdown 的行内样式，不进入 L1／L2。

### `write` 文件卡

- 文件头显示文件名、`+N`、`−0`、总行数和复制按钮；完整路径放在 `title`。
- `+N` 是本次写入的完整行数，`−0` 只表示没有删除；它不是行级 diff，避免把覆盖写误读成删除。
- 正文使用与服务端 `write.line_count` 一致的编号；预览被截断时保留完整行数并显示“代码预览已截断”。
- 行号槽与代码区共用背景，不画竖向分割线；最小宽度 1.75rem，位数增加时按内容扩展，避免左侧空白过大。
- 代码块使用 `isolate` 建立独立 stacking context；行号可以粘在横向滚动区左侧，但不会盖住时间线的 sticky 轮次头。
- 已知扩展名走 L2；未知扩展名走 L1，仍保留行号、复制和截断提示。
- 单条预览上限沿用宿主：160 行、6000 字符、每行 300 字符；超出时 `truncated=true`。

### 差异视图

- `AgentDiff` 保留 hunk 头、单行号列、`+／−` 前缀和增删底色。
- 行号列使用 `minmax(1.5rem, max-content)`，不画竖向分割线；行号与代码之间只保留间距。
- 每个 hunk 分别取“旧序列”和“新序列”做一次 Shiki 高亮，再按 `context／add／remove` 映射回显示行。
- 这样能保留 hunk 内的跨行语法；hunk 边界会重置语法状态，跨 hunk 的块注释、模板字符串等可能着色不完整。
- 语法高亮只改变 token 颜色，不改变增删底色、`+／−` 或屏幕阅读器标签。
- diff 缺少 `change` 的旧构建继续显示“历史构建未记录编辑内容”，不伪造高亮。

### 高亮器与语言白名单

`agentCodePlugin` 使用 `shiki/core` + JavaScript 正则引擎，只加载实际出现的语言：

- YAML、JSON、JSONC、Python、JavaScript、TypeScript、JSX、TSX、HTML、CSS、Markdown、SQL、TOML、XML、Diff、Shell。
- `bash`／`sh`／`shell`／`zsh` 映射到 `shellscript`；`js`、`ts`、`py`、`yml`、`md` 等常见别名同样归一化。
- 语言不在白名单、加载失败或 Shiki 异常时，回退 L1；复制、行号和滚动保持可用。
- 代码插件本身按需动态导入；每种语言是独立懒加载 chunk，未出现的语言不下载。
- 主题使用 Shiki 的 `github-light`／`github-dark` 对；当前界面为浅色，实际使用 light token。L3 的阅读浅色／深色高对比仍由 `CodeViewer` 管理，两者暂不联动。

## 体积与加载

2026-12-04 本机 Vite 8.3.8 生产构建：

- `AgentConversation` 从 425.10 KB raw／131.05 KB gzip 增至 439.55 KB raw／137.43 KB gzip，增加约 14.45 KB raw／6.38 KB gzip。
- 高亮插件 `agentCodePlugin` 为 170.05 KB raw／52.32 KB gzip，仅在出现围栏或 `write` 代码块时加载。
- 语言 chunk 按需加载：YAML 10.49 KB raw、Python 69.94 KB、Shell 41.47 KB、TypeScript 181.07 KB、TSX 175.52 KB；只加载实际出现的语言。
- 构建无 500 kB chunk 警告。

对照：先试装的官方 `@streamdown/code` 会把 Shiki 全量语言映射带进构建，生成数百个语言 chunk，其中 `cpp` 785.54 KB、`emacs-lisp` 790.01 KB；因此改为精细 Shiki 分包，并移除 `@streamdown/code` 依赖。决策见 [ADR 0044](adr/0044-Agent时间线代码块分级与Shiki精细分包.md)。

## 验证

- 前端 81 个测试文件、483 项通过；`lint`、`typecheck`、`format:check`、`build` 通过。
- 新增测试覆盖：
  - `AgentCodeBlock` 的文件名、`+N −0`、行号、Shiki token、未知语言回退和截断提示。
  - `AgentMarkdown` 的围栏行号与 Shiki token。
  - `AgentDiff` 的增删文本、语言标识和 Shiki token。
  - 扩展名到语言的映射与 plain 语言归一化。
- 8765 `build-6da867b17452?view=logs` 走查：
  - `fetch_samples.py` 写入 44 行：行号 1–44，文件头显示 `+44 −0`；1280 下着色 208 个 token；390 下代码区内部滚动宽度 940px、可视宽度 249px，页面宽度 375px，无页面级横向溢出。
  - 行号槽宽 28px、无竖向分割线；滚动到代码块位于轮次头下方时，`elementFromPoint` 命中轮次头，行号没有盖住 sticky 头。
  - `rule.yaml` diff +2/−2：保留 hunk、`+／−` 和增删底色，叠加 21 个着色 token。
  - 受控 Markdown 围栏预览：1280 显示语言头、行号 1–4 和 13 个着色 token；390 无页面级横向溢出。
- 证据在仓库外 `workbench/timeline-code-highlight-20261204/`。
- 项目方 2026-12-04 验收通过，包括行号槽缩窄、去掉竖向分割线和滚动时不覆盖 sticky 轮次头。

## 边界与风险

- Shiki 是显示层依赖；语言 chunk 加载失败时只能回退 L1，不影响规则、验证、采集或导出。
- `write` 的 `+N` 是完整行数，不是 diff 新增数；truncated 时正文只显示预览，行数仍是完整值。
- diff 高亮按 hunk 处理，跨 hunk 语法状态不连续；复杂模板字符串或块注释可能只有近似颜色。
- L2 暂不跟随 `CodeViewer` 的“深色高对比”主题；如果后续要求全站代码主题联动，另立切片。
- 历史构建的 `write` 正文和 `change` 不会回填；没有数据时保持现有空态。
- 代码块复制始终复制原文，不包含行号；行号使用 `aria-hidden`，不进入读屏和复制。

## 决策

| 决策 | 选择 | 理由 |
| --- | --- | --- |
| 标准形态 | L0／L1／L2／L3 + D 分层 | 不同场合需要不同阅读能力，分层比单一组件更可控 |
| L2 高亮器 | 精细 Shiki 分包 | 语言覆盖广，按需加载；避免官方插件全量语言 chunk |
| L3 组件 | 继续使用 `CodeViewer`／CodeMirror | 完整源码需要查找、折叠、格式化和主题；不再造第二套 |
| 行号 | 块级代码默认显示 | 便于引用和定位；行内代码不显示 |
| 语言判断 | 围栏或扩展名，不猜正文 | 避免误高亮和错误暗示 |
| diff 高亮 | 保留 D 语义，按 hunk 叠加 | 增删语义优先；跨 hunk 限制可接受 |
| 工具输出 | 保持 L0 + L3 弹窗 | 避免每个展开行挂高亮器或编辑器 |

## 后续

- 如真实构建出现 L2 未覆盖的语言，先补语言 loader 和测试，再扩白名单；不在运行时临时猜语言。
- 如需 L2 与 `CodeViewer` 主题联动，先定义代码 token 映射和深色模式边界，再改 Shiki 主题。
- 如 diff 跨 hunk 着色成为真实阅读问题，再评估基于完整旧／新文件的语法状态，而不是继续加逐行特判。
