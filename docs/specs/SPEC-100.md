---
title: Agent 时间线输入指令折叠与中文回复
spec_id: SPEC-100
document_type: spec
status: verified
owner: OpenCode
design: ../100-Agent时间线输入指令折叠与中文回复设计.md
updated: 2026-12-04
---

# Agent 时间线输入指令折叠与中文回复

## 目标

在构建详情和任务详情的 Agent 时间线中，让输入指令卡默认收起，并让新构建的 Agent 可见活动、过程说明和总结使用简体中文。

## 非目标

- 不翻译历史构建的 trace、prompt 或简报正文。
- 不翻译代码、路径、命令、YAML 键、选择器、URL、商品名或站点原文。
- 不保证供应商隐藏推理链的语言。
- 不改变时间线数据、工具行、图片、后端接口、规则、验证或采集。

## 任务与边界

| 任务 | 执行者 | 允许修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- |
| T-01 指令卡折叠 | OpenCode | `app/frontend/src/features/activity/AgentActivityRows.tsx`、相关测试 | 现有 `AgentPromptRow` | 两个版本默认收起；卡片点击、全局展开／收起和二级简报可用 |
| T-02 中文启动指令 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/tests/test_builds.py` | 现有 brief 和 prompt 生成 | build／repair／rebuild 启动指令为中文，历史回填一致 |
| T-03 语言规则 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/tests/test_builds.py` | T-02 | `work/AGENTS.md` 有中文语言规则；可见自然语言用中文，代码与键保持原样 |
| T-04 文档与验收 | OpenCode | `docs/100-Agent时间线输入指令折叠与中文回复设计.md`、`docs/specs/README.md`、`docs/README.md`、`docs/15-交接.md`、`docs/83`、`docs/84`、`docs/70`、`app/README.md` | T-01～T-03 | 现行文档与测试、8765 走查一致 |

## 验收条件

| 编号 | 级别 | 条件 |
| --- | --- | --- |
| AC-01 | MUST | 新版和经典版时间线的构建、修复、重写、补充指令卡首次出现时收起，只显示标签、时间、字数和展开箭头。 |
| AC-02 | MUST | 点击指令卡可展开／收起正文；展开后简报作为独立二级折叠，默认收起；收起状态不渲染长简报 Markdown。 |
| AC-03 | MUST | 时间线头部“展开全部活动”展开指令卡和简报，“收起全部活动”收起它们；经典版其他思考／工具行保持原展开策略。 |
| AC-04 | MUST | 新构建的 build／repair／rebuild 启动指令使用中文，并保留 `AGENTS.md`、brief 路径和输出要求；实际 prompt 与 `prompts.jsonl` 使用同一文案，无 prompt 历史的旧构建保留英文近似回填。 |
| AC-05 | MUST | 新构建的 `work/AGENTS.md` 要求可见思考摘要、过程说明、最终回复、`build-notes.md`、`compare.md` 和人工摘要使用简体中文；代码、路径、YAML 键、选择器、URL 和站点原文保持原样。 |
| AC-06 | MUST | 历史构建的 prompt 和 trace 不被重写；中文规则不改变规则、验证、采集、接口或效率报告。 |
| AC-07 | MUST | 后端 `build` 测试、`ruff`、前端测试、lint、typecheck、format、build 和文档检查通过。 |

## 验证

- 后端 `build`：151 项通过；`ruff` 通过。
- 新增后端测试：构建启动指令包含“构建规则包”，工作区 `AGENTS.md` 包含“## 语言”和“简体中文”；实际 prompt 与 `prompts.jsonl` 使用同一文案，旧构建回填保留英文。
- 前端：78 个测试文件、476 项通过；lint、typecheck、format:check、build 通过。
- 8765 `build-6da867b17452?view=logs`：
  - 新版指令卡初始 `aria-expanded=false`，高约 39.6px，正文不显示；点击后 `aria-expanded=true`，高约 116.8px，正文出现。
  - 全局“展开全部活动”展开指令卡和简报；“收起全部活动”收起。
  - 经典版初始同样收起。
- 未创建真实模型构建；中文 prompt 由单元测试检查，实际模型回复语言待真实构建复核。
- 证据在仓库外 `workbench/prompt-collapse-zh-20261204/`。
- 文档链接、示例和导出复核通过。

## 风险与回滚

- 中文启动指令会改变新构建的 prompt 文本，模型行为可能有轻微差异；路径、brief 和输出要求保持不变。
- 语言规则只能约束可见输出，不能保证隐藏推理链；工具输出为英文时可能短暂混排。
- 经典版全局按钮初始为“收起全部活动”，但输入指令卡按本规格保持收起；全局按钮仍可展开它。
- 历史构建不回溯，旧时间线展开后仍显示英文原文。
- 回滚：恢复 `AgentPromptRow` 的原展开逻辑、旧英文 prompt 和 `work/AGENTS.md` 语言段；不涉及数据迁移。
