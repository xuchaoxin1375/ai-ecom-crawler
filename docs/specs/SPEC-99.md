---
title: Agent 时间线专注模式
spec_id: SPEC-99
document_type: spec
status: verified
owner: OpenCode
design: ../99-Agent时间线专注模式设计.md
updated: 2026-12-04
---

# Agent 时间线专注模式

## 目标

在构建详情「Agent 活动」和工作台任务详情「Agent」页签提供轻量专注模式：点击后把时间线滚到全局页眉下方并扩展到视口高度，保留全局导航、时间线头部、累计用时和输入框；按 `Esc` 或按钮退出。

## 非目标

- 不隐藏全局页眉、侧栏或应用外壳。
- 不删除页面级构建页头、概览、页签或 Trace 卡片。
- 不改变时间线内容、工具展开、图片接口、后端 API、规则、验证或采集。
- 不新增全屏 API、浏览器权限或模型调用。
- 不把专注状态保存到 `localStorage`。

## 任务与边界

| 任务 | 执行者 | 允许修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- |
| T-01 专注状态与共用按钮 | OpenCode | `app/frontend/src/features/activity/AgentConversation.tsx`、`AgentFocusButton.tsx`、相关测试 | 现有 `AgentConversation` | `focus=1` 可进入／退出；`Esc` 生效且弹窗优先 |
| T-02 时间线布局 | OpenCode | `app/frontend/src/features/activity/AgentConversationNext.tsx`、`AgentActivityTimeline.tsx` | T-01 | 新版和经典版专注高度、滚动定位、宽度上限和普通布局互不影响 |
| T-03 页签清理 | OpenCode | `app/frontend/src/features/builds/BuildDetailPage.tsx`、`app/frontend/src/features/workbench/WorkbenchTaskDetailPage.tsx` | T-01 | 切换构建视图或任务概览页签时移除 `focus` |
| T-04 文档与验收 | OpenCode | `docs/99-Agent时间线专注模式设计.md`、`docs/specs/README.md`、`docs/README.md`、`docs/15-交接.md`、`docs/70-采集Agent活动时间线统一设计.md` | T-01～T-03 | 文档与测试、8765 走查一致 |

## 验收条件

| 编号 | 级别 | 条件 |
| --- | --- | --- |
| AC-01 | MUST | 新版和经典版时间线头部都有「专注模式」按钮；窄屏显示「专注／退出」，桌面显示完整标签。 |
| AC-02 | MUST | 点击后 URL 增加 `focus=1`，刷新、分享和首次直开都保持专注；按钮或 `Esc` 移除参数并恢复普通布局。 |
| AC-03 | MUST | Radix 图片／源码弹窗打开时，`Esc` 先关闭弹窗，不退出专注。 |
| AC-04 | MUST | 专注时时间线面板从全局 56px 页眉下方开始，高度为 `calc(100dvh - 3.5rem)`，底部贴合视口；正文仍只滚动时间线内部。 |
| AC-05 | MUST | 普通布局高度和页面结构不变；专注只把时间线滚到视口高度，不删除构建页头、概览或页签。 |
| AC-06 | MUST | 构建详情 `?view=logs` 和工作台任务详情 `?view=agent` 都可用；经典版和新版都可用；页面滚动位置不导致时间线头部被固定页眉遮挡。 |
| AC-07 | MUST | 切换构建视图或任务概览页签时移除 `focus`，不把专注参数带到非时间线内容。 |
| AC-08 | MUST | 不调用模型，不改变后端接口、数据或 `runtime.llm_calls=0`；前端测试、lint、typecheck、format、build 和文档检查通过。 |

## 验证

- 前端：78 个测试文件、476 项通过；lint、typecheck、format:check、build 通过。
- 新增测试覆盖：URL 切换、`Esc` 退出、弹窗占用 `Esc`、新版／经典版专注高度类。
- 8765 `build-6da867b17452?view=logs`，1280×900：
  - 新版面板 `top=56`、`height=844`、`bottom=900`，日志区 582px。
  - 经典版面板 `top=56`、`height=844`，日志区 537px。
  - `Esc` 后 URL 回到 `?view=logs`，按钮恢复「专注模式」。
- 8765 同构建 390×844：新版面板 `top=56`、`height=788`、`bottom=844`，日志区 448px；`scrollWidth=clientWidth=390`。
- 8765 工作台任务详情 `n-b45f411d1099?view=agent`：经典版专注面板 `top=56`、`height=844`，日志区 537px。
- 证据在仓库外 `workbench/timeline-focus-20261204/`。
- 文档：`check_docs_links.py --require-tracked`、`check_examples.py`、`export_docs.py` 及导出复核通过。

## 风险与回滚

- 专注模式通过负底边距抵消页面底部 padding；如果宿主页面在时间线后新增常驻区块，需要复核滚动定位和底部贴合。
- 直接改 URL 只带 `focus=1`、不带 `view=logs|agent` 时，时间线组件不挂载，专注不会生效；这是有意避免在没有时间线的页签误入专注。
- 页面级构建页头仍在文档中，专注时只是滚到视口上方；需要查看页头时向上滚回。
- 回滚：移除 `focus` 参数处理、专注按钮和两个时间线的专注高度类；不涉及后端和数据迁移。
