---
title: Agent 对话时间线与输入提示词设计
document_type: design
status: active
updated: 2026-12-04
---

# Agent 对话时间线与输入提示词设计

> 2026-12-04 更新：输入指令卡改为默认收起，点击卡片或“展开全部活动”展开；构建启动指令和可见总结改为中文；见[100](100-Agent时间线输入指令折叠与中文回复设计.md)。

## 用途与边界

本页定义构建详情和任务详情「Agent 活动」里的对话式工作台：操作员能先看到本次输入提示词和构建简报，再看到模型的思考、工具调用和输出；思考、工具和简报等可折叠内容默认展开（2026-12-04 起输入指令卡改为默认收起，见[100](100-Agent时间线输入指令折叠与中文回复设计.md)），并可在会话内继续发送补充指令。Markdown 渲染改用 Streamdown。

覆盖：

- 输入提示词、构建简报、自动修复指令和人工补充指令的展示。
- 构建详情与任务详情的对话式布局、输入框、全部展开/收起和初始滚动位置。
- 成功构建继续会话；继续仍走宿主预检、验证和候选安装门禁。
- Streamdown 的 Markdown 渲染、CJK 换行和代码块控制。

不覆盖：

- [79](79-Agent活动时间线多轮对话与规则迭代设计.md) 的逐轮 turn 表、候选按轮保存、会话失效自动回放分支和每轮人工激活。
- 独立聊天页、全局会话列表、附件、多人共享线程和模型选择器。
- 运行 worker 时间线、请求日志和运行分析图表。
- 自动激活候选、原地改写已发布规则或自动启动采集。

## 现状

当前时间线只投影助手文本、思考、工具和末尾状态；实时构建没有用户消息事件。构建实际发送的是固定启动指令加 `input/build-brief.md`，但界面从模型输出开始，操作员看不到“模型被要求做什么”。`build_continuations` 只保存消息哈希和长度，`react-markdown` 只定制了段落、列表、链接、行内代码和代码块，标题、表格等使用浏览器默认样式。

## 决策

### 指令是时间线的一等行

输入提示词以用户指令卡显示在时间线最前面：

| 类型 | 来源 | 展示 |
| --- | --- | --- |
| 构建指令 | 构建启动时实际发送的 prompt | 指令卡 + 可展开的 `build-brief.md` |
| 修复指令 | 修复构建启动时的 prompt | 指令卡 + 可展开的 `repair-brief.md` |
| 重写指令 | 全量重写启动时的 prompt | 指令卡 + 可展开的 `rebuild-brief.md` |
| 自动修复指令 | 主机验证失败后的自动修复 prompt | 指令卡，含轮次和失败摘要 |
| 补充指令 | 操作员在继续会话时发送的正文 | 指令卡；旧记录正文缺失时明确说明 |

旧构建没有 prompt 文件时，宿主按构建模式合成对应启动指令，并读取仍存在的 `input/*-brief.md`；不伪造不存在的正文。

### 提示词落在构建工作区

新增 `out/prompts.jsonl`，每条记录包含 `id`、`kind`、`label`、`created_at`、`text` 和可选 `brief_path`。文本按 trace 同一规则脱敏并截断；brief 在读取时按 40,000 字符上限截断。工作区被清理时提示词随 trace 一起消失，不进入任务账本。

人工补充指令的脱敏正文写入 `build_continuations.message_text`，供提示词文件缺失或历史构建回看；旧记录该列为空时显示“历史补充指令的正文未保留”。

### 成功构建也可继续

`continue_session` 不再只接受失败和中断构建；任何 `FINISHED` 构建只要会话和工作区可用，都可以发送补充指令。继续仍是同一构建记录、同一 OpenCode 会话和同一工作区，完事后重新走预检、验证、候选安装和激活门禁。取消的构建不能继续。

### 经典版与新版可切换

Agent 对话保留两个实现，头部提供“返回新版 / 返回经典版”开关：

- 经典版：单条时间线，默认全部展开，初始停在提示词；继续输入框在面板底部。
- 新版：按指令分成轮次（初始构建、自动修复、人工补充），每轮有轮次头和状态；输入框固定在面板底部；Running 时可在输入框旁“停止本轮”（暂停当前模型轮次，保留会话）。
- 选择写入 `localStorage` 的 `ecom.agentTimeline.version`（`classic` 或 `next`），默认新版（2026-12-02 转正）；切换不改变构建数据、trace、验证或候选。
- 新版保留经典版的提示词卡、ANSI 清理、Streamdown 和工具源码弹窗；不引入第二套后端。

2026-12-02 增补：新版经 [84](84-Agent时间线Diff与Thinking展示设计.md) 验收后，由 [85](85-Agent时间线新版转正设计.md) 转正为默认；无存储值或非法值进入新版，显式选择经典版的用户保持经典版。切换和记忆语义不变。

### 继续请求先确认、后连接

`POST /api/builds/{id}/continue` 先做轻量校验、占用槽位并把构建标成 `RUNNING`，立即返回 202；OpenCode 会话重连和 prompt 发送移到后台线程。服务启动慢或会话不可用不再让输入框等数秒；后台失败会把构建置为 `FINISHED/failed`，并把 continuation 标为 `FAILED`。

构建同时返回：

- `elapsed_seconds`：从首次构建开始的总耗时。
- `turn_started_at` / `turn_elapsed_seconds`：最近一次人工补充指令开始的当前轮耗时；没有补充指令时等于总耗时。时间线末尾状态行优先显示当前轮耗时。

### 默认全部展开，初始停在提示词

思考、工具组、工具入参/输出、指令简报默认展开；时间线头部提供“收起全部/展开全部”。初始进入时停在顶部，让操作员先看到输入指令；点击“回到最新”后才恢复自动跟随。2026-12-02 实现增补：新版时间线改为智能展开，最新思考和小 diff 展开、旧思考和大 diff 收起；经典版仍默认全部展开，见[84](84-Agent时间线Diff与Thinking展示设计.md)。2026-12-04 修订：输入指令卡默认收起，点击卡片或全局“展开全部”展开；经典版其他行仍保持全部展开，见[100](100-Agent时间线输入指令折叠与中文回复设计.md)。

### 工具输出剥离终端颜色码

构建 Agent 在 Windows 上运行 PowerShell 命令时，stdout/stderr 会带 `ESC[31;1m` 等 ANSI 颜色码；原样展示会出现 `□[31;1m`。宿主在 trace 写入和读取旧 trace 时都调用 `strip_ansi`，前端 `formatTimelineValue`、工具输出和 Markdown 包装再兜底一次。下载的旧 trace 文件本身不重写，界面和后续新 trace 不再显示控制符。

### 用 Streamdown 渲染 AI Markdown

Markdown 从 `react-markdown` 切到 Streamdown 2.x：

- 面向流式输出，能补全未闭合的 Markdown；当前实时时间线仍可能收到不完整片段。
- 内置 GFM 表格、任务列表、删除线、代码块复制/下载和链接安全。
- 通过 `@streamdown/cjk` 处理中文换行和自动链接边界。
- 不启用 `@streamdown/code`：Shiki 会生成大量语言分块，构建详情路由体积和首屏成本过高；代码块保留等宽、复制和下载，不做语法高亮。
- 组件只保留一个 `AgentMarkdown` 包装，时间线不直接依赖渲染库。

Streamdown 使用 shadcn 语义变量；项目在 `@theme` 中把 `background/foreground/muted/border/primary` 映射到现有令牌，并用 `.agent-markdown` 收紧标题、表格、引用和代码块排版。

## 机制

```mermaid
sequenceDiagram
    autonumber
    actor U as 操作员
    participant UI as Agent 对话
    participant API as 构建 API
    participant BM as BuildManager
    participant WS as 构建工作区
    participant OC as OpenCode 会话
    U->>UI: 打开构建的 Agent 活动
    UI->>API: GET /api/builds/:id/messages
    API->>WS: 读取 out/prompts.jsonl 和 input/*-brief.md
    API-->>UI: 指令、简报、思考、工具、文本
    U->>UI: 输入补充指令并发送
    UI->>API: POST /api/builds/:id/continue
    API->>BM: continue_session
    BM->>WS: 记录 build_continuations.message_text
    BM->>OC: 继续同一会话
    OC-->>BM: 思考、工具和文本事件
    BM->>API: 预检、验证、候选安装
    API-->>UI: 构建状态与时间线
```

## 数据与接口

- `out/prompts.jsonl`：只读展示，不进入任务主库。
- `build_continuations.message_text TEXT NOT NULL DEFAULT ''`：迁移只加列；旧数据保留为空。
- `GET /api/builds/{id}/messages`：`timeline` 增加 `prompt_kind`、`label`、`detail`、`detail_label`、`detail_truncated`、`unavailable`；提示词行使用 `kind=text, role=user`。
- `POST /api/builds/{id}/continue`：允许成功构建；服务端仍校验会话、工作区、站点活跃构建和只读模式。
- 时间线最多 200 条；提示词行优先保留，超出时仍显示指令和最近事件。

## 失败与安全

| 情况 | 行为 |
| --- | --- |
| 提示词文件缺失 | 合成启动指令；brief 缺失时只显示指令，不伪造简报 |
| 旧补充指令无正文 | 显示“正文未保留”，保留时间和长度 |
| 会话或工作区不可用 | 输入框禁用并在输入框上方显示原因；仍可在「更多」重新构建 |
| 构建已取消 | 原会话已结束，不复用；输入框上方和 Agent 活动顶部显示“构建已取消，不能继续输入”，并提供「重新构建」入口 |
| 构建进行中、只读或配置不可读 | 输入框禁用并在输入框上方显示原因，不发送请求；锁定输入框边框保持红色；点击不会进入光标，输入框短暂闪动并把焦点移到原因提示 |
| 成功构建继续后验证失败 | 写回同一构建，保留失败证据；不自动激活候选 |
| 提示词含密钥或页面正文 | 按 trace 规则脱敏和截断；brief 独立上限 |

## 验收

| 编号 | 场景 | 判据 |
| --- | --- | --- |
| AC-01 | 初始提示词 | 构建详情和任务详情先显示启动指令；brief 可展开；2026-12-04 起指令卡和 brief 默认收起，见[100](100-Agent时间线输入指令折叠与中文回复设计.md) |
| AC-02 | 后续指令 | 自动修复和人工补充指令按时间插入；旧正文缺失有说明 |
| AC-03 | 全部展开 | 思考、工具组、工具详情默认展开；头部全局收起/展开生效 |
| AC-04 | Markdown | 标题、列表、表格、引用、代码块和 CJK 文本正常渲染；代码块可复制/下载 |
| AC-05 | 继续会话 | 失败、中断和成功构建均可发送；取消、运行中、只读和会话不可用时禁用并说明；继续请求快速返回，连接在后台完成 |
| AC-06 | 当前轮计时 | 继续后显示当前轮耗时，不再沿用首次构建的总耗时 |
| AC-07 | 版本切换 | 经典版与新版预览可切换并记住选择；新版按轮次分组、输入框固定，Running 时可停止本轮 |
| AC-08 | 回归与证据 | 后端受影响分组、`ruff`、前端测试/lint/typecheck/format/build 通过；8765 走查 |

真实模型继续会话需要单独预算授权；本地测试使用 fake adapter。

## 与既有设计的关系

- [46](46-构建会话时间线设计.md) 的“指令块”和折叠规则在本轮落地；默认展开和入口位置按本页调整。
- [70](70-采集Agent活动时间线统一设计.md) 的 Trace 行原语保持不变；Markdown 库由本页修订。
- [79](79-Agent活动时间线多轮对话与规则迭代设计.md) 的输入框和继续会话先落最小版本；turn 表、自动回放和每轮候选激活仍待后续切片。
- [78](78-构建预算与会话延续设计.md) 的预算 `detach` 和至少 1200 秒继续预算不变。
