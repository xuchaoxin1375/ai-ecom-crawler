---
title: Agent 时间线工具调用摘要与详细等级
spec_id: SPEC-103
document_type: spec
status: verified
owner: OpenCode
design: ../103-Agent时间线工具调用摘要与详细等级设计.md
updated: 2026-12-04
---

# SPEC-103：Agent 时间线工具调用摘要与详细等级

## 目标

让构建详情和工作台任务详情的默认 Agent 时间线支持可调整的显示详细等级，并把工具调用从“原始命令和路径堆叠”改成可扫描的动作摘要；失败、运行中、文件写入和编辑仍保持高可见性。

## 非目标

- 不修改后端事件、trace、API 数据结构或构建执行。
- 不改变经典版的“展开全部／收起全部”语义；经典版只复用摘要和长组限制。
- 不引入新的依赖、虚拟列表、全文检索或工具语义解析服务。
- 不实现跨会话持久化；等级是当前时间线实例的前端状态。
- 不回溯翻译历史构建的思考或助手正文。

## 任务与边界

| 任务 | 执行者 | 允许修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- |
| T-01 显示模型 | OpenCode | `app/frontend/src/features/sites/buildTimelineModel.ts`、同目录测试 | 现有 `BuildTimelineItem` | 工具类别、动作词、目标摘要、shell 摘要和组汇总有单元测试 |
| T-02 等级与工具行 | OpenCode | `app/frontend/src/features/activity/AgentActivityRows.tsx` | T-01 | 精简／标准／详细行为落地；失败和运行中不被隐藏；shell 入参显示为命令／脚本代码块 |
| T-03 等级控制 | OpenCode | `app/frontend/src/features/activity/AgentConversationNext.tsx` | T-02 | 头部可切换三档；切换后默认开合状态刷新 |
| T-04 回归与分页 | OpenCode | `app/frontend/src/features/activity/AgentConversationNext.test.tsx`、`AgentActivityTimeline.test.tsx`、`app/frontend/src/features/sites/BuildTimeline.test.tsx` | T-01～T-03 | 三档、skill、shell、grep、长组前 8 条和“显示其余”有测试 |
| T-05 悬停预览与间距 | OpenCode | `app/frontend/src/features/activity/AgentActivityRows.tsx`、`AgentConversationNext.test.tsx`、`app/frontend/src/components/ui/trace.tsx` | T-02 | 标准／精简档工具组、过程工具行和思考悬停展开、移出恢复；点击可固定；事件间距增到 12px |
| T-06 文档与走查 | OpenCode | `docs/103-Agent时间线工具调用摘要与详细等级设计.md`、`docs/specs/SPEC-103.md`、`docs/README.md`、`docs/specs/README.md`、`docs/15-交接.md`、`docs/70`、`docs/83`、`docs/84` | T-01～T-05 | 文档与实现、测试、8765 证据一致 |

## 验收条件

| 编号 | 级别 | 条件 |
| --- | --- | --- |
| AC-01 | MUST | 新版默认时间线头部提供「精简／标准／详细」三档，默认标准；切换后行和详情的默认开合与等级一致。 |
| AC-02 | MUST | `skill` 显示为「加载技能 + 技能 id」，`read` 显示路径末两级，`shell` 显示短命令摘要，`grep`／`glob` 显示模式；完整路径或命令仍可从 tooltip 和详情查看。 |
| AC-03 | MUST | 连续过程工具组头显示类别汇总（例如「运行 8 · 搜索 2」），不再只有总次数；标准档组内最多显示前 8 条，其余可「显示其余 N 次调用」。 |
| AC-04 | MUST | 精简档默认只显示类别汇总，不渲染成员行；悬停或点击可展开成员行，单条过程工具默认显示一行摘要。 |
| AC-05 | MUST | 失败和运行中的工具始终可见；失败行自动展开；标准档长组不隐藏失败或运行中的成员。 |
| AC-06 | MUST | 思考行收起时显示首行预览，展开后只显示完整正文；标准档只展开最新思考；精简／标准档的折叠思考支持悬停预览。 |
| AC-07 | MUST | `write`、`edit`／`patch` 的现有文件卡和 diff 卡不被工具摘要改写；经典版仍可展开全部。 |
| AC-08 | MUST | 1280／390 无页面级横向溢出；sticky 轮次头不被工具行覆盖。 |
| AC-09 | MUST | 前端测试、lint、typecheck、format、build 通过；8765 真实构建走查三档和失败行。 |
| AC-10 | MUST | 标准档和精简档的折叠工具组、单条过程工具行和思考行支持悬停预览：进入约 160ms 后展开、快速移出不展开、移出恢复；悬停期间点击固定展开；触屏和键盘仍可通过点击／键盘展开；`write`、`edit`、图片和指令不启用悬停预览。 |
| AC-11 | MUST | 时间线事件列和工具组成员行的条目间距从 8px 增至 12px，不改变字号、行高、状态和折叠层级。 |
| AC-12 | MUST | `shell` 工具详情直接显示命令／脚本代码块，不显示原始 `"command"` JSON；代码块有行号、Shiki 高亮、复制和内部滚动，Python heredoc／`-c` 优先按 Python 高亮。 |

## 验证

- 前端 81 个测试文件、494 项通过；`lint`、`typecheck`、`format:check`、`build` 通过；构建无 500 kB 警告。
- 8765 `build-6da867b17452?view=logs`：
  - 标准档组头显示 `读取 3`、`运行 1 · 读取 1`、`运行 8 · 搜索 2`；`加载技能` 行显示 `product-crawl-workflow`；`grep` 行显示 `compose|parts:`。
  - 展开 `运行 8 · 搜索 2` 后显示前 8 条，底部出现「显示其余 2 次调用」；失败的 `grep` 行保持可见并自动展开入参。
  - 悬停 `读取 3` 组约 160ms 后展开 3 行，快速移出不展开，移出恢复折叠；悬停期间点击后移出仍保持展开，再点击折叠。单条过程工具行和思考正文同样支持。
  - 精简档默认 9 个工具组只显示类别汇总，失败组仍展开；悬停或点击可展开成员行。详细档 9 个组全部展开。
  - 事件列和工具组成员行间距从 8px 增至 12px。
  - 失败 Python heredoc 行的工具详情显示「python 脚本」代码块：16 行、行号、Python 高亮、复制，不再显示原始 `"command"` JSON。
  - 1280 页面宽度 1265px、390 页面宽度 375px，无页面级横向溢出；三档控件在 390 下位于 215–353px。
- 证据在仓库外 `workbench/timeline-tool-ux-20261204/`。
- 未改后端；未创建真实模型构建。
- 项目方 2026-12-04 验收通过，包括三档、工具摘要、命令代码块、精简／标准悬停、思考悬停和 12px 间距。

## 风险与回滚

- Shell 摘要只做字符串规则，复杂命令可能只显示近似目标；完整命令保留在 tooltip 和命令代码块。
- 精简档默认隐藏多调用组成员行，可悬停、点击或切换等级查看；不删除数据。
- 详细档可能一次性展开大量行和详情，页面很长；默认标准档避免这个问题。
- 悬停预览延迟约 160ms；快速扫过不触发，移出恢复，点击可固定；标准档和精简档启用，触屏和键盘不依赖悬停。
- 回滚：移除等级控制、悬停预览和未分页列表；恢复原始工具行拼接；不涉及后端或数据迁移。
