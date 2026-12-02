---
title: Agent 时间线新版转正设计
document_type: design
status: verified
updated: 2026-12-02
---

# Agent 时间线新版转正设计

## 用途与边界

[84](84-Agent时间线Diff与Thinking展示设计.md) 的新版时间线已由项目方验收。本页只处理“从预览转正”：

- 新版（`AgentConversationNext`）成为默认视图。
- 经典版（`AgentActivityTimeline`）保留为可切换的兼容视图。
- 去掉“新版预览”徽标和“试用新版”文案，改成对等的“返回经典版／返回新版”。

不覆盖：

- 不删除经典版，不合并两套组件。
- 不改变构建数据、trace、`timeline[].change`、智能展开规则或后端 API。
- 不回填旧构建的编辑内容。
- 不新增时间线设置页；切换仍写入现有 `localStorage` 键。

## 现状

`AgentConversation` 读取 `localStorage` 的 `ecom.agentTimeline.version`：

- 只有值为 `next` 时进入新版，其余情况（空、`classic`、非法值）都进入经典版。
- 经典版头部显示“试用新版”；新版头部显示“新版预览”徽标和“返回经典版”。

这使新版仍像实验入口：新用户看不到已验收的 diff 和智能展开，每次都要先点“试用新版”。

## 决策

### 默认与记忆

| 存储值 | 初始视图 |
| --- | --- |
| `classic` | 经典版 |
| `next` | 新版 |
| 空或非法值 | 新版（新默认） |

- 显式选择过经典版的用户不被强制切换。
- 空值进入新版后，沿用现有“记住选择”的行为写入 `next`。
- 切换只影响视图，不重新请求或改写构建数据。

### 文案与可访问性

- 新版头部移除“新版预览”徽标。
- 新版描述改为“按轮次分组，智能展开；输入框固定在底部。切换到经典版不会丢失构建数据。”
- 新版日志区 `aria-label` 改为“Agent 对话”。
- 新版切换到经典的按钮：可见文字“返回经典版”，`aria-label`“返回经典版 Agent 对话”。
- 经典版切回新版的按钮：可见文字“返回新版”，`aria-label`“返回新版 Agent 对话”。
- 经典版自身的布局、默认全部展开和 `aria-label`“Agent 活动时间线”不变。

## 机制

```mermaid
flowchart TD
  A[读取 ecom.agentTimeline.version] -->|classic| B[经典版]
  A -->|next| C[新版默认]
  A -->|空或非法值| C
  B -->|点击 返回新版| C
  C -->|点击 返回经典版| B
  C --> D[智能展开 + edit diff]
  B --> E[全部展开 + 经典行]
```

## 实现落点

- `app/frontend/src/features/activity/AgentConversation.tsx`：默认值、切换文案和图标。
- `app/frontend/src/features/activity/AgentConversationNext.tsx`：移除预览徽标，调整描述和 `aria-label`。
- `app/frontend/src/features/activity/AgentConversation.test.tsx`：默认、显式经典、非法值和往返切换。
- 现有 `AgentConversationNext.test.tsx`、`AgentActivityTimeline.test.tsx` 保持各自组件的展开和空态覆盖。

## 验证

- 前端 `npm test`、`npm run lint`、`npm run typecheck`、`npm run format:check`、`npm run build`。
- 8765 走查：无存储值时进入新版；显式选经典版后刷新仍为经典版；再切回新版；两条路径都不丢构建数据。
- 390 视口检查头部按钮换行和日志区无页面级横向溢出。
- 文档链接和导出复核。

## 回滚

把 `readVersion()` 的默认分支改回 `classic`，并恢复“试用新版／新版预览”文案即可；不需要数据迁移或后端回退。

## 实现记录

2026-12-02 已实现，项目方验收通过：

- `AgentConversation` 默认改为 `next`；只有显式存储 `classic` 时进入经典版，空值和非法值进入新版。
- 新版移除“新版预览”徽标，日志区 `aria-label` 改为“Agent 对话”；切换按钮改为“返回经典版／返回新版”。
- 经典版布局、全部展开和“Agent 活动时间线”标签未改。
- 前端 417 项测试、lint、typecheck、format、build 通过；8765 用 `build-9ab87f718a95` 走查默认新版、显式经典刷新保持、往返切换和 390 视口，页面横向溢出为 0。
- 证据在仓库外 `workbench/timeline-promote-20261202/`。
