---
title: Agent 时间线新版转正
spec_id: SPEC-85
document_type: spec
status: verified
owner: OpenCode
design: ../85-Agent时间线新版转正设计.md
updated: 2026-12-02
---

# SPEC-85：Agent 时间线新版转正

## 目标

把已验收的新版 Agent 时间线设为默认，同时保留经典版切换，让新用户直接看到 edit diff 和智能展开。

## 非目标

- 不删除经典版或合并两套时间线组件。
- 不改变构建数据、trace、`timeline[].change`、智能展开规则或后端 API。
- 不回填旧构建的编辑内容。
- 不新增设置页或第二种存储键。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 默认与文案 | OpenCode | `app/frontend/src/features/activity/AgentConversation.tsx`、`AgentConversationNext.tsx` | 经典版组件和后端 | 无 | 空值/非法值进入新版；`classic` 保持经典；徽标和“试用”文案移除；往返按钮可用 |
| T-02 测试 | OpenCode | `app/frontend/src/features/activity/AgentConversation.test.tsx`、相关测试 | 组件行为以外的数据契约 | T-01 | 默认、显式经典、非法值、往返切换和 aria 标签有覆盖 |
| T-03 文档与走查 | OpenCode | `docs/85-Agent时间线新版转正设计.md`、`docs/specs/`、`docs/15-交接.md`、`docs/README.md` | 真实模型调用 | T-01、T-02 | 8765 走查、390 视口、文档链接和导出通过 |

共享文件只由协调者更新；本切片不改后端和构建运行时。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 无存储值或非法值时进入新版；存储 `classic` 时进入经典版；存储 `next` 时进入新版。 |
| AC-02 | MUST | 新版无“新版预览”徽标；新版描述和 `aria-label` 符合设计；切换按钮为“返回经典版／返回新版”，且可访问名称明确。 |
| AC-03 | MUST | 经典版布局、默认全部展开和 `aria-label` 保持原行为；切换不重新请求或改写构建数据。 |
| AC-04 | MUST | 前端测试、lint、typecheck、format、build 通过；8765 走查无存储值、显式经典、往返切换和 390 视口。 |
| AC-05 | MUST | 文档链接和导出复核通过；交接页和规格索引状态同步。 |

## 验证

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

2026-12-02：T-01～T-03 已实现，项目方验收通过。

- 默认分支改为 `next`；显式 `classic` 保持经典版，空值和非法值进入新版。
- 新版移除“新版预览”徽标，切换文案改为“返回经典版／返回新版”，日志区标签改为“Agent 对话”。
- 前端 417 项测试、lint、typecheck、format、build 通过。
- 8765 用 `build-9ab87f718a95` 走查默认新版、显式经典刷新保持、往返切换和 390 视口；页面横向溢出为 0。
- 项目方验收通过；证据在仓库外 `workbench/timeline-promote-20261202/`。

## 证据

- 记录在仓库外 `workbench/timeline-promote-20261202/`：8765 默认视图、显式经典版刷新后保持、往返切换、390 视口和测试命令摘要。
- 不启动真实模型；使用现有构建记录或受控 fixture。

## 风险与回滚

- 显式选择经典版的用户不应被静默切走；以 `localStorage` 值为准。
- 默认分支写错会把所有用户推回经典版；由默认、非法值和显式经典三组测试覆盖。
- 回滚只需把默认分支改回 `classic` 并恢复预览文案，无数据迁移。
