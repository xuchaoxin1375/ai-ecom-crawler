---
title: Agent 时间线代码块分级与 Shiki 精细分包
document_type: adr
status: Accepted
validation: partial
updated: 2026-12-04
---

# ADR 0044：Agent 时间线代码块分级与 Shiki 精细分包

## 状态与适用范围

**Accepted**（2026-12-04，项目方确认代码块需要分层并采用 Shiki + 行号方向；页面验收待完成）。本 ADR 决定 Agent 时间线的代码显示等级和 L2 高亮实现。

适用于构建详情和任务详情的 Agent 活动时间线，包括 Markdown 围栏、`write` 和 `edit`／`patch`。不改变 `CodeViewer` 的完整源码查看器、规则、验证、采集或导出；工具入参／输出仍使用 L0 预览和 L3 弹窗。

## 背景

时间线里同时存在四类代码：

- 助手文本和思考中的 Markdown 围栏。
- `write` 写入的文件正文。
- `edit`／`patch` 的行级 diff。
- 工具入参／输出和完整源码。

它们需要的阅读能力不同：短片段只需要等宽和复制，文件写入需要文件名、行号和语言着色，diff 需要增删语义，完整源码需要查找、折叠和格式化。此前三处分别使用 Streamdown、`AgentWriteView` 和 `AgentDiff`，行号与高亮不一致；完整源码则使用 CodeMirror `CodeViewer`。

项目方在 2026-12-04 明确要求：不同场合允许不同显示等级，但必须先定义标准，不能按页面随意发挥。

## 决策

### 分层而不是单一组件

采用[代码块分级与语法高亮设计](../101-Agent时间线代码块分级与语法高亮设计.md)中的 L0／L1／L2／L3 + D：

- L0：纯文本，无行号、无高亮；用于未知语言、行内代码、工具输出和日志。
- L1：L0 + 行号；用于多行但语言未知或不在白名单的代码。
- L2：L1 + 语言标识 + Shiki 高亮；用于 Markdown 围栏和已知扩展名的 `write`。
- L3：CodeMirror 完整源码查看器；用于规则、JSON、HTML、事件和工具源码弹窗。
- D：差异视图；保留行号、`+／−` 和增删底色，再叠加语法高亮。

语言只从围栏信息或文件扩展名判断；块级代码默认行号，行内代码没有行号；L3 不内联到每个时间线行。

### L2 使用精细 Shiki 分包

新增 `shiki`、`@shikijs/langs`、`@shikijs/themes`，通过 `shiki/core` + JavaScript 正则引擎创建 highlighter。`agentCodePlugin` 按需动态导入，语言 chunk 按实际出现的语言加载。

白名单：YAML、JSON、JSONC、Python、JavaScript、TypeScript、JSX、TSX、HTML、CSS、Markdown、SQL、TOML、XML、Diff、Shell。未知语言、加载失败或 Shiki 异常回退 L1。

### D 视图保留增删语义

`AgentDiff` 继续由宿主 `difflib` 结果驱动。每个 hunk 分别对旧序列和新序列着色，再按 `context／add／remove` 映射；不改变 hunk 头、行号、`+／−`、底色或屏幕阅读器标签。已知限制是 hunk 边界会重置语法状态，跨 hunk 的块注释或模板字符串可能只有近似颜色。

### L3 不变

`CodeViewer` 继续使用 CodeMirror 6，提供查找、折叠、换行、主题和格式化；不在时间线每个展开行挂编辑器。工具入参／输出仍为 L0 预览，通过“查看源码”打开 L3。

## 备选方案

| 方案 | 结论 | 原因 |
| --- | --- | --- |
| 官方 `@streamdown/code` 全量 Shiki | 否决 | 试装后生成数百个语言 chunk，`cpp` 785.54 KB、`emacs-lisp` 790.01 KB；官方插件把全部语言映射带进构建 |
| 全部复用 CodeMirror `CodeViewer` | 否决 | 每个块挂编辑器偏重，当前只覆盖 JSON／YAML／HTML／text；时间线会变成一组编辑器 |
| Prism／highlight.js 第三套高亮 | 否决 | 已有 Shiki 和 CodeMirror 两套边界；再引入会扩大 token 与主题维护成本 |
| 只开行号，不高亮 | 否决 | 不满足“高亮 + 行号”的目标；L2 仍缺语言着色 |
| 精细 Shiki 分包 + CodeMirror L3 | 采用 | 语言按需加载，L2 与 L3 职责清晰，体积可控 |

## 后果

- 正面：时间线代码块有一致的行号、语言识别、高亮和复制；完整源码仍保留 CodeMirror 能力；新增高亮器按需加载，语言不进首屏。
- 负面：`AgentConversation` 增加约 14.45 KB raw／6.38 KB gzip；高亮插件约 170.05 KB raw／52.32 KB gzip，首次出现代码时加载；每种语言增加独立 chunk。
- 负面：diff 高亮按 hunk 处理，跨 hunk 语法状态不连续；L2 暂不跟随 `CodeViewer` 的深色高对比主题。
- 复审：如果真实构建出现白名单外语言、Shiki 主题与设计系统冲突，或语言 chunk 加载失败率不可接受，按本 ADR 重新评估语言集合、主题映射或回退策略。

## 验证

- [docs/101](../101-Agent时间线代码块分级与语法高亮设计.md) 记录分层、映射、体积和走查数据。
- 前端测试覆盖 L2 文件卡、Markdown 围栏、diff、未知语言回退和扩展名映射。
- 8765 走查 `build-6da867b17452` 的 `write` 与 `rule.yaml` diff，以及受控 Markdown 围栏；记录 1280／390、内部滚动和页面级横向溢出。
- 高亮不影响复制原文、规则哈希、验证或采集执行。
