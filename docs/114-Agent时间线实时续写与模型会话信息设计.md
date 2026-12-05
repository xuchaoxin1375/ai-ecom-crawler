---
title: Agent 时间线实时续写与模型会话信息设计
document_type: design-brief
status: accepted
updated: 2026-12-05
---

# Agent 时间线实时续写与模型会话信息设计

本页修复一个问题并补一项基本信息：构建结束后继续发送补充指令时，Agent 活动时间线在整轮处理期间没有新内容，直到轮次结束才一次性出现；同时把模型、会话和上下文模式放进时间线头部，减少在「Agent 活动」和「构建事实」之间来回切换。

## 背景与问题

- 继续对话复用同一构建、同一 OpenCode 会话和同一工作区。上一轮结束时已经写过 `out/trace.json`。
- `/api/builds/{id}/messages` 原先先判断 trace 是否存在，存在就直接返回 trace 时间线。续写期间旧 trace 仍在，接口每 0.3 秒返回同一份旧数据，SSE 指纹不变，所以浏览器没有新帧；新 trace 只在轮次结束或取消时写入。
- `_live_timeline` 原先把 `message_delta` 和 `reasoning` 缓存在内存列表里，只在遇到工具事件或轮次结束时合并成一条。一个较长的文本回复在工具调用前不会改变时间线，即使事件流早已到达。
- 时间线头部只显示状态和累计用时；模型、会话 ID 和上下文模式在「构建事实」里，对话过程中不可见。

## 目标与非目标

目标：

- 续写轮次从发送指令开始就能持续看到新的思考、文本和工具行，不再等 trace 落盘。
- 事件日志完整时完全以事件流为准；事件日志缺失开头时用旧 trace 补齐历史，不重复显示。
- 构建结束后仍以 trace 为完整输出和工具入参／输出的来源。
- 时间线头部显示模型、会话 ID 和上下文模式；有 token 数据时显示输入／输出 tokens。

非目标：

- 不改自动跟随策略；初始仍停在顶部，用户点「回到最新」后才跟随。
- 不新增模型选择器、独立会话页或会话列表。
- 不把实时 token 用量从事件流补齐；token 仍来自构建终态的 trace 元数据。
- 不改变 `/messages` 的响应字段和前端时间线数据结构。

## 实时续写行为

### 数据来源选择

`BuildManager.messages` 按构建状态选择来源：

| 状态 | 来源 | 说明 |
| --- | --- | --- |
| 运行、暂停、校验中 | 事件日志 | 优先实时流；`live=true` |
| 已结束、已取消 | `trace.json` | 完整 messages、tools、reasoning 和截断标记 |
| 运行中但事件日志为空 | `trace.json` | 保留旧轮次可读，不伪造新输出 |

运行中如果事件日志的第一条不是 `build_created` 或 `build_forked`，视为日志被截断或从会话中途恢复：读取旧 trace 时间线，只取第一条实时事件之前的历史作为前缀，并按 `kind + created_at + role + text + name + call_id` 去重后拼到实时时间线前面。正常续写的事件日志包含整段会话，不会触发这次 trace 读取。

trace 时间线按文件 `mtime + size` 缓存；只有事件日志不完整时才读取，避免 SSE 每 0.3 秒解析大文件。

### 增量文本与思考

`_live_timeline` 在处理第一个 `message_delta` 时就创建文本条目，后续 delta 直接追加到同一个条目；`reasoning` 同理。遇到工具事件时结束当前文本／思考块，下一段文本创建新条目。这样每次 `messages()` 调用都会返回当前已生成的部分文本，SSE 指纹随 delta 变化，浏览器能持续刷新。

轮次边界必须单独结束文本和思考块：`prompt_sent`、`finished`、`error`、`phase_changed=executing`，以及 `text_started`、`text_ended`、`step_started`、`step_ended`、`idle` 进度事件都会 flush。否则新补充指令的文本会追加到上一轮最后一段助手文本，思考会追加到上一轮思考块；界面看起来只有新指令、没有回复。`session.reasoning.ended` 是同一轮的完整思考快照，会更新该轮已有的思考块，不会在文本块之后新建重复块。

保留原有行为：

- 单条文本最多 8000 字符；单段思考使用设置页的单段上限，默认 12000 字符；
- reasoning 的最终全文事件与 delta 拼接结果相同时不重复追加；
- 工具行仍按 `call_id` 配对输入、输出、diff 和 write 预览；
- 时间线仍只保留最近 200 条。

### 序列

```mermaid
sequenceDiagram
  participant B as 浏览器
  participant API as FastAPI /events
  participant BM as BuildManager
  participant LOG as 事件日志
  participant TR as trace.json
  B->>API: GET /api/builds/{id}/events
  loop 每 0.3 秒
    API->>BM: messages(build_id)
    alt 运行中且有事件
      BM->>LOG: 读取 message_delta / reasoning / tool
      LOG-->>BM: 增量事件
      BM-->>API: 增量 timeline，live=true
    else 已结束
      BM->>TR: 读取 trace
      TR-->>BM: 完整 messages / tools
      BM-->>API: 完整 timeline
    end
    API-->>B: 指纹变化时推送 timeline 帧
  end
```

## 模型与会话信息

`AgentActivityTimeline` 和 `AgentConversationNext` 头部共用 `AgentSessionMeta`，显示：

- 模型：`providerID/id (variant …)`，完整值在 `title`；
- 会话：OpenCode 会话 ID，等宽字体、单行截断，完整值在 `title`；
- 上下文：`独立会话`、`回放上下文` 或 `沿用旧会话`，`title` 补充源构建和源会话 ID；
- tokens：构建结束后有 `token_usage` 时显示输入和输出（含 reasoning），窄屏隐藏。

数据来自现有 `BuildStatus`；`describe()` 已经返回 `context_mode`、`context_source_build_id`、`context_source_session_id` 和 `model`，本轮只补前端类型和展示，不新增接口。

## Trace 保留限制与设置

默认值按“先保留，再截断”设计，不再让早期轮次占满预算：

| 限制 | 默认 | 可设置范围 | 作用 |
| --- | --- | --- | --- |
| 单段思考上限 | 12000 字符 | 1000–100000 | 单条 reasoning 和实时思考块 |
| 思考总量上限 | 100000 字符 | 10000–1000000 | 写入 trace 时保留最近思考 |

- 总量超出时从最早轮次开始丢弃，保留最近内容；单段上限只截断该段自身。
- 设置入口在 `/settings/data` 的「构建 Trace 限制」卡；保存后只影响之后写入的 trace 和之后的实时思考块，已有 trace 不重写。
- 新接口：`GET/PUT /api/system/build-trace-settings`；设置持久化在 `settings` 表，损坏或旧值回退默认。
- 实时事件流和 trace 写入共用同一个单段上限；`BuildManager._write_trace` 在写入时读取设置。
- 其他 trace 预算（工具输出、消息文本、写入预览、diff 大小等）仍按原固定值，未在本切片开放。

## 数据契约

`GET /api/builds/{id}/messages` 响应字段不变：

- `live`：运行中使用事件流时为 `true`；结束后的 trace 读取仍为 `false`。
- `timeline`：运行中为当前事件流的部分结果；结束后为 trace 的完整结果。
- `messages`／`reasoning`：运行中从当前时间线提取，结束后的 trace 读取保持原逻辑。
- `timeline_truncated`：合并 trace 前缀、prompt 或 200 条上限任一触发时为 `true`。

错误和回退：

- 事件日志读取失败回退到 workspace `session.ndjson`；仍为空时回退 trace。
- trace 读取或 JSON 解析失败按空 trace 处理，事件流仍可显示。
- 缓存按构建 ID 和文件版本失效；`_write_trace` 后主动清除。

## 验证

- 后端 `build` 195 项、`api` 255 项通过，新增：
  - 部分文本在轮次结束前可见；
  - 续写轮次的文本和思考与上一轮分开；
  - `reasoning.ended` 不重复创建思考块，也不切断正在输出的文本；
  - 运行中优先实时事件，不返回旧 trace；
  - 事件日志从会话中途开始时，旧 trace 前缀与新事件合并；
  - trace 思考总量超出时保留最近轮次；
  - build trace 设置默认值、范围、API 往返和损坏回退。
- 前端 86 个测试文件 522 项通过，新增 `AgentSessionMeta` 组件测试、时间线头部集成断言和设置页保存／校验；lint、typecheck、format、build 通过。
- 8765 用 `build-skatepro.es-cd928d94b6d5` 做真实 `1+1` 续写：新轮次下显示独立回复 `2`，上一轮末尾没有被追加；运行中 `messages.live=true`，头部显示模型、会话和上下文。该轮没有 reasoning 输出，思考块去重由现有“总结”轮和单测覆盖。轮询日志和运行中／结束截图在仓库外 `workbench/timeline-live-continuation-20261205/`。
- 用真实 `session.ndjson` 重建 44 段 reasoning 后以默认限制调用 `build_trace`：44 段全部保留、34379 字符，包含“总结”轮思考；说明默认值覆盖本次长会话。结果在 `workbench/timeline-live-continuation-20261205/trace-reasoning-retention.txt`。
- 8765 `/settings/data` 走查：默认 12000／100000，保存 20000／200000 后 API 回读一致，再恢复默认；390 宽度无页面级横向溢出。

## 已知边界

- 实时 token 用量仍不可见；只有构建结束后 trace 元数据可用。
- 构建结束后的 trace reasoning 默认保留最近 100000 字符；超出后仍会丢最早内容。单段 12000 字符，超出时截断该段。两者都可在设置页调低或调高。
- 其他 trace 预算（工具输出、消息文本、写入预览、diff 大小）仍固定，未在本切片开放。
- 自动跟随仍按原设计：进入页面停在顶部，点「回到最新」后跟随。若后续确认要更接近 OpenCode WebUI，可单独调整发送后的滚动和跟随策略。
- `AgentSessionMeta` 的 tokens 在窄屏隐藏；完整 token 明细仍在「构建事实」。
