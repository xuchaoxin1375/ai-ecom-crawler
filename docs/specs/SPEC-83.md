---
title: Agent 对话时间线与输入提示词
document_type: spec
status: implemented
owner: OpenCode
design: ../83-Agent对话时间线与输入提示词设计.md
updated: 2026-12-02
---

# SPEC-83：Agent 对话时间线与输入提示词

## 目标

让构建详情和任务详情的 Agent 活动先展示输入提示词和构建简报，再展示模型活动；支持成功构建继续对话；所有折叠行默认展开；Markdown 使用 Streamdown 渲染。

## 非目标

- 不做 [79](../79-Agent活动时间线多轮对话与规则迭代设计.md) 的 turn 表、会话失效自动回放、逐轮候选和每轮激活。
- 不改运行状态机、导出白名单和结果有效性口径。
- 不引入完整聊天页、会话列表、附件或模型选择器。
- 不启用 Shiki 代码高亮和 Mermaid/数学插件。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 提示词历史 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/src/ecom_crawler/harness/trace.py` | 任务账本提示词正文 | 现有构建工作区 | `out/prompts.jsonl` 写入构建/修复/重写/自动修复 prompt；旧构建可合成启动指令；brief 读取和脱敏有界 |
| T-02 补充指令落库 | OpenCode | `app/src/ecom_crawler/runtime/models.py`、`runtime/store.py`、`web/app.py` | 旧表重建 | SQLite 迁移 | `build_continuations.message_text` 可空迁移；继续接口保存脱敏正文；成功构建可继续 |
| T-03 对话前端 | OpenCode | `app/frontend/src/features/activity/`、`features/builds/BuildDetailPage.tsx`、`features/workbench/WorkbenchTaskDetailPage.tsx`、`lib/api.ts` | 运行详情和任务结果页 | T-01、T-02 | 指令卡先显示；全部展开/收起；初始停在提示词；输入框按状态禁用 |
| T-04 Markdown | OpenCode | `app/frontend/src/features/activity/AgentMarkdown.tsx`、`styles/index.css`、`package.json` | 现有代码查看器 | Streamdown 2.x | 标题、表格、列表、代码块、CJK 正常；移除 react-markdown；不引入 Shiki 分块 |
| T-05 继续与计时 | OpenCode | `builds.py`、`web/app.py`、`lib/api.ts`、`AgentConversationNext.tsx` | 运行状态机 | T-02 | 继续请求先 202 后后台连接；`turn_started_at`／`turn_elapsed_seconds` 返回并在时间线显示；Running 可停止本轮 |
| T-06 版本切换 | OpenCode | `features/activity/AgentConversation.tsx`、`AgentConversationNext.tsx`、`BuildDetailPage.tsx`、`WorkbenchTaskDetailPage.tsx` | 旧版删除 | T-03 | 经典版/新版可切换并持久化；新版按轮次分组、输入框固定、停止按钮可用 |
| T-07 回归与证据 | OpenCode | `app/tests/test_builds.py`、前端测试、`docs/` | 真实模型调用 | T-01～T-06 | 后端受影响分组、`ruff`、前端测试/lint/typecheck/format/build、8765 走查 |

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 构建详情和任务详情先显示启动指令；`build-brief.md` 可展开且默认展开。 |
| AC-02 | MUST | 自动修复指令和人工补充指令按时间插入；旧补充记录正文缺失时显示说明。 |
| AC-03 | MUST | 思考、工具组、工具入参/输出默认展开；头部“收起全部/展开全部”改变所有行。 |
| AC-04 | MUST | Markdown 标题、列表、表格、引用、代码块和 CJK 文本可读；代码块复制/下载可用；不产生 Shiki 语言分块。 |
| AC-05 | MUST | 失败、中断和成功构建可发送补充指令；取消、运行中、只读、配置不可读或会话不可用时按钮禁用，并在输入框上方和 Agent 活动顶部显示原因；锁定输入框拒绝焦点，边框保持红色并在点击时闪动提示；取消态提供重新构建入口；继续先返回 202，后台连接。 |
| AC-06 | MUST | 工具输出、思考、消息和提示词不显示 ANSI 控制符；旧 trace 读取时也清理，前端有兜底。 |
| AC-07 | MUST | 继续后使用当前轮耗时；经典版/新版可切换并记住选择，默认见 [SPEC-85](SPEC-85.md)；新版按轮次分组、固定输入框，Running 时可停止本轮。 |
| AC-08 | MUST | 后端 `build` 和 `api` 分组、`ruff`、前端测试、lint、typecheck、format、build 通过；8765 走查记录写入证据。 |

## 验证记录

- 后端：`python app/tests/run.py build -q` 169/169 通过；`python app/tests/run.py api -q` 251/251 通过；`ruff check app` 通过。
- 前端：405 项测试、lint、typecheck、format:check、build 通过。
- 真实构建 `build-9ab87f718a95`：8765 输入提示词和 16,564 字符 build brief 可见；继续后时间线 129 条；指令卡、思考、工具组和工具入参/输出默认展开；Markdown 列表、标题和代码块渲染正常；接口和界面中的 19 处 ANSI 工具输出已清理，`FullName` 表头正常显示。项目方在页面发送过 29 字补充指令，随后本轮手动取消；本轮耗时显示 396 秒，未再启动真实模型轮次。经典版/新版切换、继续先 202 和 Running 停止按钮由组件/集成测试覆盖。
- 未执行真实模型继续会话；按预算授权另行验证。
