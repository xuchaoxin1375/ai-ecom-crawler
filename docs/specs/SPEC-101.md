---
title: Agent 时间线代码块分级与语法高亮
spec_id: SPEC-101
document_type: spec
status: verified
owner: OpenCode
design: ../101-Agent时间线代码块分级与语法高亮设计.md
updated: 2026-12-04
---

# Agent 时间线代码块分级与语法高亮

## 目标

在 Agent 时间线中建立可复用的代码显示分级，并让 Markdown 围栏、`write` 和 `edit`／`patch` 按适用等级获得行号、语言标识和 Shiki 语法高亮，同时保持 L0 工具输出和 L3 完整源码查看器的边界。

## 非目标

- 不改变 `CodeViewer` 的查找、折叠、换行、主题和格式化。
- 不把工具入参／输出改成行内高亮；仍为 L0 预览 + L3 弹窗。
- 不引入代码执行、编辑、保存或虚拟列表。
- 不回溯历史 trace 的 `write` 正文或 `change`。
- 不保证 diff 跨 hunk 的完整语法状态。
- 不新增全局深色模式或让 L2 跟随 `CodeViewer` 主题。

## 任务与边界

| 任务 | 执行者 | 允许修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- |
| T-01 分级标准 | OpenCode | `docs/101-Agent时间线代码块分级与语法高亮设计.md`、`docs/adr/0044-Agent时间线代码块分级与Shiki精细分包.md` | 现有 CodeViewer 与时间线设计 | L0／L1／L2／L3 + D 的适用场合和硬规则明确 |
| T-02 Markdown 围栏 | OpenCode | `app/frontend/src/features/activity/AgentMarkdown.tsx`、`agentCode.tsx`、`agentCodePlugin.ts`、相关测试 | T-01 | 围栏有行号；语言已知时高亮；插件按需加载；失败回退纯文本 |
| T-03 `write` 文件卡 | OpenCode | `app/frontend/src/features/activity/AgentCodeBlock.tsx`、`AgentActivityRows.tsx`、相关测试 | T-01 | 文件名、`+N −0`、行号、高亮、复制、截断提示和内部滚动可用 |
| T-04 diff 高亮 | OpenCode | `app/frontend/src/features/activity/AgentActivityRows.tsx`、相关测试 | T-01 | 保留 hunk、行号、`+／−` 和底色；按 hunk 叠加高亮；未知语言回退 |
| T-05 依赖与分包 | OpenCode | `app/frontend/package.json`、`package-lock.json`、`vite.config.ts`、`styles/index.css` | T-02 | 精细 Shiki 分包；语言按需加载；无 500 kB 警告 |
| T-06 文档与验收 | OpenCode | `docs/101`、`docs/specs/SPEC-101.md`、`docs/README.md`、`docs/specs/README.md`、`docs/15-交接.md`、`docs/70`、`docs/81`、`docs/83`、`docs/84`、`docs/87`、`app/README.md`、`docs/21` | T-01～T-05 | 现行文档与实现、测试、8765 走查一致 |

## 验收条件

| 编号 | 级别 | 条件 |
| --- | --- | --- |
| AC-01 | MUST | 文档定义 L0／L1／L2／L3 + D，并写明 Markdown、`write`、diff、工具输出和完整源码的映射。 |
| AC-02 | MUST | Markdown 围栏块级代码默认显示行号；语言已知时显示 Shiki 高亮；语言缺失或未知时仅显示行号和纯文本。 |
| AC-03 | MUST | `write` 显示文件名、`+N`、`−0`、完整行数、复制、行号和语法高亮；未知扩展名回退 L1；截断有提示。 |
| AC-04 | MUST | `edit`／`patch` 保留 hunk、行号、`+／−` 前缀和增删底色，并叠加语法高亮；未知语言或缺少 `change` 时保持现有语义。 |
| AC-05 | MUST | 高亮器按需加载，语言白名单和别名明确；加载失败或未知语言回退 L1，不破坏复制、行号和滚动。 |
| AC-06 | MUST | `CodeViewer`／L3 和工具输出 L0 不被改写；不在时间线每行挂 CodeMirror。 |
| AC-07 | MUST | 1280／390 无页面级横向溢出；长代码在块内滚动；行号槽不画竖向分割线，滚动时行号不覆盖时间线 sticky 轮次头；行号不进入复制和读屏。 |
| AC-08 | MUST | 前端测试、lint、typecheck、format、build 通过；8765 走查 Markdown、`write` 和 diff。 |

## 验证

- 前端 81 个测试文件、483 项通过；`lint`、`typecheck`、`format:check`、`build` 通过。
- `AgentConversation` 425.10 KB raw／131.05 KB gzip → 439.55 KB raw／137.43 KB gzip；`agentCodePlugin` 170.05 KB raw／52.32 KB gzip，按需加载；构建无 500 kB 警告。
- 8765 `build-6da867b17452?view=logs`：
  - `fetch_samples.py` 44 行写入：行号 1–44、文件头 `+44 −0`、208 个着色 token；行号槽 28px、无竖向分割线，滚动时轮次头保持在行号之上；390 下代码内部滚动 940／249px，页面宽度 375px。
  - `rule.yaml` diff +2/−2：21 个着色 token，hunk、行号和增删底色保留。
  - 受控 Markdown 围栏：行号 1–4、13 个着色 token；1280／390 无页面级横向溢出。
- 证据在仓库外 `workbench/timeline-code-highlight-20261204/`。
- 项目方 2026-12-04 验收通过，包括行号槽缩窄、去掉竖向分割线和滚动时不覆盖 sticky 轮次头。
- 未改后端；未创建真实模型构建。

## 风险与回滚

- Shiki 语言 chunk 加载失败时回退 L1；不影响规则、验证或采集。
- `write` 的 `+N` 是完整行数，不是 diff 新增数；截断时正文只显示预览。
- diff 高亮按 hunk 处理，跨 hunk 的块注释或模板字符串可能不完整。
- L2 暂不跟随 `CodeViewer` 深色高对比；如需要另立切片。
- 回滚：恢复 `AgentMarkdown` 的 `lineNumbers={false}` 和无插件状态，恢复 `AgentWriteView`／`AgentDiff` 的纯文本渲染，移除 Shiki 依赖和 `agentCodePlugin`；不涉及数据迁移。
