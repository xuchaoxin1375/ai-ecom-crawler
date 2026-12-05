---
title: 采集 Agent 活动时间线：方案调研与接入设计
document_type: design-brief
status: accepted
updated: 2026-12-05
---

# 采集 Agent 活动时间线：方案调研与接入设计

> **术语说明（2026-12-03）**：本文标题中的“采集 Agent”沿用旧叫法，实际指构建 Agent 的 LLM 活动，不是采集执行器。采集 Agent 的统称定义见[用户角色与职责](31-用户角色与职责.md)、[开发、界面与运行时概念说明](27-开发与运行时概念行话说明.md)和[术语表](术语表.md)。

## 用途与边界

本页回答两个问题：市面上有哪些适合“AI 大模型活动时间线”的成熟方案；本项目如何以最小改造接入。范围只覆盖构建 Agent 的模型活动：

- 思考、工具调用、模型文本与结论、阶段与结果、审批与错误。
- 构建详情、任务详情、规则与修复抽屉、构建列表/状态行。
- 统一事件投影、行语法、术语、密度和入口。

**不包含**：运行 worker 时间线、任务事件账本、请求日志、运行分析图表、独立聊天页、输入框、模型选择、左侧会话列表、新的后端 API。运行详情保留现有表格/日志并增加构建 Agent 活动入口，不套用本时间线；请求日志和运行分析形态不变。

旧 `BuildTimeline`、`BuildWorkSummary` 和规则抽屉内联摘要只作为现状与回退基线，不作为必须保留的架构。目标是把它们收敛为一套事件投影和一套行组件；旧实现可以在迁移完成后删除或替换。

> 2026-11-30 更新：任务详情的 compact 摘要已移除；任务详情改为完整 Agent 活动视图（`?view=agent`），按构建版本切换并复用 `AgentActivityTimeline`。本页 compact 相关段落作为历史设计保留，最新实现见[75](75-新站任务与Agent活动时间线设计.md)。

> 2026-12-04 更新：时间线新增构建视觉证据缩略图、图片读取／截图工具行内联图片、常驻累计耗时和滚动区悬浮回到底部按钮；对话面板改用可见视口高度；实现和边界见[98](98-Agent时间线视觉证据与累计耗时设计.md)。

> 2026-12-04 更新：构建详情和任务详情的时间线新增 URL 驱动的专注模式（`focus=1`），把时间线面板扩展到视口高度，保留全局页眉、侧栏、时间线头部和输入框；页面级构建页头不删除，专注时滚到其下方。实现见[99](99-Agent时间线专注模式设计.md)。

> 2026-12-04 更新：输入指令卡改为默认收起，点击卡片或“展开全部活动”展开；构建 Agent 的可见活动和总结使用中文，代码、路径、YAML 键和选择器保持原样。实现见[100](100-Agent时间线输入指令折叠与中文回复设计.md)。

> 2026-12-04 更新：新版时间线新增精简／标准／详细三档；工具行改用动作词和短目标，连续过程工具组头显示类别汇总，标准档长组前 8 条按需展开，标准／精简档的折叠组、过程工具行和思考支持悬停预览，事件间距增至 12px，失败和运行中始终可见。实现见[103](103-Agent时间线工具调用摘要与详细等级设计.md)。

> 2026-12-05 更新：属性审阅和视觉证据从时间线下方移到 Agent 活动内的“时间线／属性审阅／视觉证据”子页签，默认显示时间线；构建详情和工作台任务详情一致，避免页面纵向过长。视觉证据见[98](98-Agent时间线视觉证据与累计耗时设计.md)，属性审阅见[113](113-属性采集与审阅设计.md)。

> 2026-12-05 更新：新版时间线增加右边缘轮次导航和整轮回复折叠；宽屏用索引细轨，窄屏用页头“轮次”菜单，点击跳转并聚焦目标轮次。经典版保持现状。实现见[115](115-Agent活动轮次导航与回复折叠设计.md)。

## 结论

**推荐采用 shadcn/ui 新版 AI Elements 的 `Trace` 作为行原语（copy-in），配合现有 React/Tailwind/Radix 组件，做一层领域适配。** 不引入 assistant-ui 运行时、Ant Design X、CopilotKit 或 OpenCode session-ui。

理由：

- `Trace` 专门表达“Agent 做了一步什么”：图标、句子标题、状态、耗时、可展开详情；思考、工具、计划、任务、子代理都由它组合，和 OpenCode 的紧凑转录语法最接近，DSH 的对话视图也采用类似行语法。
- 它是 copy-in 源码，不是 npm 运行时。registry 源只依赖 `cn` 和 `collapsible`，不需要 `ai` 或 `@ai-sdk/react`；我们可以保留自己的数据模型、SSE/轮询、滚动和脱敏边界。
- MIT，shadcn/ui 仓库活跃（2026-11-27 仍有提交）；旧 `elements.ai-sdk.dev` 已宣布 2026 年 11 月底停止，迁移到 shadcn，新项目不应再选旧入口。
- React 19 + Tailwind 4 + Radix 与现有栈一致；不需要换应用架构，也不需要引入第二套 UI 框架。

assistant-ui 是第二选择，只在需要“完整聊天线程/实时 OpenCode 会话”时考虑。它的 OpenCode runtime 仍是 experimental，且需要运行中的 OpenCode server；历史构建 trace 不应为它引入 runtime。

## 调研范围与核对口径

- 核对日期：2026-11-30。
- 主要来源：官方文档、官方 registry 源码、npm registry 元数据、GitHub 仓库元数据。
- 未做浏览器实测、bundle 实测和读屏实测；这些是 spike 的验收项，不写成已验证。
- 产品实现（OpenCode、DSH、Cursor、Claude Code 等）只作交互语法参考，不当作可安装组件。
- 观测产品（Langfuse、LangSmith、Arize Phoenix 等）是独立 trace 产品，不是行组件；本设计不把它们接入日常时间线。

## 市场盘点

| 方案 | 形态与许可 | 可复用的部分 | 接入代价 | 结论 |
| --- | --- | --- | --- | --- |
| shadcn/ui AI Elements：`Trace`、Chain of Thought、Task、Tool、Reasoning | copy-in React 组件；MIT；Tailwind；无运行时 | 统一行原语、状态、折叠、嵌套、键盘/读屏；思考/工具/任务/计划都可组合 | 复制 `trace.tsx` + `collapsible.tsx`，替换图标/令牌；无新运行时 | **首选** |
| assistant-ui（`@assistant-ui/react`） | npm 包；MIT；React 18/19；runtime/provider | `MessagePrimitive.Parts`、tool UI、自动滚动、无障碍；OpenCode runtime 适配器 | 引入 runtime/store/Zustand 等依赖；历史 trace 需要静态 runtime 适配；OpenCode 适配器 experimental | 第二选择；只在需要完整会话线程时 |
| Prompt Kit | copy-in shadcn 风格；MIT；React | Chain of Thought、Reasoning、Tool、Steps、Chat Container | 与 `Trace` 功能重叠；生态和统一原语不如 shadcn 新版；需要自己拼装 | 备选/参考 |
| Ant Design X `ThoughtChain` | npm 包；npm 元数据 MIT；React；依赖 `antd ^6.1.1` | 现成的 Agent 调用链：`items`、`status`、`collapsible`、嵌套 | 引入 antd、CSS-in-JS、ThemeProvider；与现有 Tailwind/Radix 设计系统冲突；依赖偏重 | 不推荐 |
| CopilotKit | npm 包；MIT；React/Angular/移动端；runtime/AG-UI | 生成式 UI、工具渲染、human-in-the-loop、agent 状态 | 需要 provider/runtime/agent 协议；面向交互式 agent，不是只读历史时间线 | 超出本次范围 |
| OpenCode `session-ui`/`timeline-next` | `@opencode/session-ui`，`private: true`，MIT，SolidJS + Kobalte | 转录式紧凑行、工具活动组、思考折叠、自动跟随、末尾状态行 | 不是 React/npm 可安装包；只能参考或移植；会引入 Solid 运行时 | 视觉参考 |
| DeepSeek Harness WebUI 轨迹视图 | MIT；React + Cordis 客户端插件 | 对话/轨迹双视图、turn 分组、时长概览、虚拟化表格 | 不是独立 React 组件；依赖 DSH session/store/slots，脱离 runtime 不能工作 | 只参考；本轮不采用 |
| Langfuse / LangSmith / Arize Phoenix | 独立观测产品 | span/waterfall、trace 审计、失败定位 | 不是可嵌入的行组件；只能 iframe 或深链 | 不作行组件 |

### 为什么把 `Trace` 放在第一位

shadcn 文档对 `Trace` 的定义是“一组行，每行有图标、标题、可选描述和状态”；它同时提供 `running`、`error`、`pending` 状态、折叠、嵌套、键盘和读屏语义。我们只需要这一层，不需要 AI SDK 的 `useChat` 或消息运行时。

核对 registry 源码后，`trace` 的依赖只有：

- `dependencies: ["cn"]`
- `registryDependencies: ["collapsible"]`
- 源码约一百多行，使用 `Collapsible`、`TraceLine`、`TraceIcon`、`TraceTitle`、`TraceDescription`、`TraceCollapsible*`。

这比引入一个完整聊天库更符合本项目：时间线是只读投影，数据来自构建消息和构建状态，不需要 composer、runtime、thread list 或工具执行。

### 为什么不再选旧 AI SDK Elements

旧 `elements.ai-sdk.dev` 页面明确提示：

> AI Elements is moving to shadcn/ui. This project will be deprecated at the end of November 2026.

旧项目安装过的 copy-in 代码仍可工作，但新项目应使用 `ui.shadcn.com` 的 AI Elements。继续引用旧入口会得到一个停止维护的组件来源，也会错过 `Trace` 这层统一原语。

### 为什么 assistant-ui 不是默认方案

assistant-ui 的强项是“聊天线程 + runtime”：消息、附件、工具调用、自动滚动、线程历史，以及 OpenCode/AG-UI 等 runtime 适配。它适合做完整的 Agent 会话界面，不是只读历史时间线。

本项目的构建会话已经由 OpenCode 托管，历史结果落在 `out/trace.json` 和 `/api/builds/{id}/messages`。如果为了渲染历史 trace 引入 assistant-ui，需要：

- 增加 `AssistantRuntimeProvider` 和 runtime/store 依赖。
- 把构建消息投影成 `ThreadMessageLike` 或自定义 runtime。
- 处理它与现有 React Query、SSE、自动跟随、折叠状态的职责重叠。

它的 `@assistant-ui/react-opencode` 适配器也确实存在，但官方标注 experimental，并且需要一个运行中的 OpenCode server。构建服务回收后，历史构建不能依赖它。**因此它保留为“未来需要完整实时会话页”时的候选，不作为本次时间线的基础。**

### 为什么 Ant Design X 不推荐

`ThoughtChain` 的语义非常接近：可视化 Agent 对 Actions/Tools 的调用链，支持 `status`、`collapsible`、嵌套和自定义节点。如果项目本来就用 Ant Design，这会是一个省事的选项。

但当前前端是 React + Tailwind 4 + Radix 自有组件层。引入 `@ant-design/x` 会同时引入：

- `antd ^6.1.1` 和 CSS-in-JS 主题系统。
- 额外的图标、动画、代码高亮和 `mermaid` 依赖。
- 与现有 `text-ink`、`border-line`、`rounded-panel` 等令牌并行的第二套设计语言。

为一个时间线组件付出这套成本不划算。除非后续整体迁到 Ant Design，否则不选。

### 为什么 OpenCode/DSH 只能参考

OpenCode `session-ui` 的 `package.json` 显示 `"private": true`，依赖 `solid-js`、`@kobalte/core` 等，不是可安装的 React 包；它的 `timeline-next` 是很好的视觉和交互参考，但不能直接放进当前 React 应用。

DSH 的轨迹视图是 Cordis 客户端插件，组件依赖 DSH 的 session/store/slots；它适合作为完整执行轨迹的产品参考，但不适合本次只读 LLM Agent 活动时间线，也不应为了它引入 Cordis。

## 现状与问题（迁移前）

| 页面/区域 | 当前实现 | 数据 | 问题 |
| --- | --- | --- | --- |
| 构建详情「Agent 活动时间线」 | `BuildTimeline`（迁移前） | `/api/builds/{id}/messages` + SSE | 自研行/组/折叠；和任务详情、规则抽屉是两套渲染 |
| 任务详情「Agent 活动摘要」 | `BuildWorkSummary` | `/api/builds/{id}` + `/messages`，构建中 5 秒轮询 | 最近 3 段思考 + 8 次工具 + 结论；与构建详情重复 |
| 规则与修复抽屉「模型修复摘要」 | 内联摘要 | `/messages` | 最近 2 段思考 + 420 字结论，截断规则独立；标题不统一 |
| 构建详情「运行状态」 | 最近事件 | `BuildStatus.events` | 与时间线重复表达，没有统一状态行 |
| 构建列表/最近构建 | 状态 + 最近事件 | 构建列表 API | 状态词和颜色与详情页未统一 |

核心问题不是“缺少一个组件”，而是：

- 同一构建在不同页面有不同标题、不同截断、不同空态。
- 工具分组、折叠默认值、失败展开、耗时格式各自实现。
- 术语混用：思考/推理、工具/工具调用、结论/修复摘要、日志/Trace/时间线。
- 新增页面时会继续复制一套摘要逻辑。

## 目标架构

```mermaid
flowchart LR
  A["/api/builds/{id}/messages<br/>timeline"] --> P["buildActivityAdapter"]
  B["/api/builds/{id}<br/>state / events / validation"] --> P
  P --> M["AgentActivity[]"]
  M --> F["AgentActivityTimeline<br/>full"]
  M --> C["AgentWorkSummary<br/>compact"]
  F --> T["shadcn Trace<br/>TraceLine / TraceCollapsible"]
  C --> T
  N["构建列表 / 构建状态<br/>现有状态徽标，不改"]
```

数据仍来自现有接口，首期不新增 API：

```mermaid
sequenceDiagram
  participant UI as 构建详情/任务详情
  participant API as FastAPI
  participant BM as BuildManager
  UI->>API: GET /api/builds/{id}/messages
  alt 构建运行中
    API->>BM: 事件流生成 live timeline
  else 构建已结束
    API->>BM: trace.json 生成 trace timeline
  end
  BM-->>API: timeline items
  API-->>UI: timeline + state
  UI->>UI: buildActivityAdapter 投影为 AgentActivity[]
```

### 统一事件模型

```ts
type AgentActivityKind =
  | "reasoning"
  | "tool"
  | "message"
  | "phase"
  | "approval"
  | "result"
  | "error";

type AgentActivityStatus =
  | "pending"
  | "running"
  | "success"
  | "failed"
  | "cancelled"
  | "skipped";

type AgentActivityActor = "agent" | "operator" | "system";

interface AgentActivity {
  id: string;
  at: string | null;
  kind: AgentActivityKind;
  actor: AgentActivityActor;
  status: AgentActivityStatus;
  title: string;
  subject?: string;
  summary?: string;
  detail?: string;
  durationMs?: number | null;
  groupId?: string;
  severity?: "info" | "warning" | "danger";
  source: "build";
}
```

约束：

- `id` 必须稳定。优先使用工具 `call_id`；缺失时使用 `build_id + kind + index + created_at`，live → trace 切换不改变行 ID。
- 工具的 `input`/`output` 继续使用后端 `_redact`、截断和 HTML 判断；前端只渲染，不重新拼接原始 HTML。
- 思考可见性继续受 `ECOM_BUILD_CAPTURE_REASONING` / `ECOM_BUILD_PERSIST_REASONING` 控制；未开启时显示统一说明，不伪造。
- 任务运行没有模型思考；本设计不生成 `reasoning`，也不把任务事件投影成 Agent 活动。
- 首期仍最多展示 200 条；完整内容以 trace 下载为准。

### 投影适配器

| 适配器 | 输入 | 输出 | 说明 |
| --- | --- | --- | --- |
| `buildTimelineToActivity` | `BuildMessages.timeline` | `AgentActivity[]` | text/reasoning/tool；连续 tool 生成 `groupId` |
| `buildStatusToActivity` | `BuildStatus` | `AgentActivity[]` | 构建阶段、最近里程碑、审批/依赖、结果；只用于 status，不铺满 full |
| `groupActivities` | `AgentActivity[]` | `AgentActivityGroup[]` | 连续工具合并；组头数量/状态/总耗时 |
| `compactActivities` | `AgentActivity[]` | `AgentActivity[]` | 最新思考 + 最近 8 次工具 + 最后结论；供 compact |

迁移复用现有 `buildTimelineModel.ts` 的分组和 `toolVerb`/`toolSubject`，由 `AgentActivityRows` 统一消费；三个页面不再各自实现截断和行语法。

## 组件接入设计

### 复制范围

只复制两个文件，保持最小依赖：

- `components/ui/trace.tsx`：shadcn registry 的 `trace` 源码。
- `components/ui/collapsible.tsx`：项目使用的 Radix `Collapsible` 包装。

shadcn 同时提供 Base UI 与 Radix 两套 registry；本项目选 Radix 版本，`Collapsible` 使用 `@radix-ui/react-collapsible`，不要混用两套 primitive。

不复制 `code-block.tsx`、`message.tsx`、`bubble.tsx`，也不安装 `ai`/`@ai-sdk/react`。工具入参/输出继续用现有 `<pre>` 和 Prism 样式；助手文本继续用现有 `react-markdown`。

注意事项：

- registry 源码里的 `IconPlaceholder` 是 shadcn 文档站占位，复制后换成 `lucide-react` 的 `ChevronRight`。
- 源码里的 `cn` 直接复用项目 `src/lib/cn.ts`。
- `Trace` 使用 `text-muted-foreground`、`text-destructive`、`ring` 等 shadcn 变量；复制后按项目令牌替换，或在外层用 `className` 覆盖。不要为了一个组件引入全局 shadcn CSS 变量。
- MIT 代码需要保留来源和许可。已新增根目录 `THIRD_PARTY_NOTICES.md`，记录 shadcn/ui、文件路径、MIT 许可和源 URL。

### 行映射

| 当前数据 | AgentActivity | Trace 组合 | 默认行为 |
| --- | --- | --- | --- |
| `kind: "reasoning"` | `reasoning` | `TraceCollapsible` + `Brain` + 「思考」/「正在思考」+ 时间 | 流式中展开；结束后折叠；无捕获时统一说明 |
| `kind: "tool"` | `tool` | `TraceCollapsible` + 工具图标 + 动词/目标 + 状态 + 耗时 | 失败默认展开；运行中 spinner；详情显示脱敏入参/输出 |
| 连续 tool | 组 | `TraceCollapsible` + `Wrench` + 「工具活动」+ N 次 + 总耗时 | 运行中组展开；历史大组折叠 |
| `kind: "text", role: "assistant"` | `message` | 现有 Markdown 段落 | 常驻；长文折叠 |
| `kind: "text", role: "user"` | `message` | 右侧指令块（现有样式） | 常驻或折叠 |
| 构建阶段/里程碑 | `phase` | `TraceLine` 或状态行 | 只在 status/组头出现，不铺满 full |
| 审批/依赖 | `approval` | 现有审批区；必要时 `TraceLine` | 不放进时间线主体，避免和工具行混淆 |
| 构建结果 | `result` | 末尾状态行 | 完成/失败/取消 + 耗时 + 验证摘要 |
| 错误 | `error` | `TraceLine status="error"` | 标题写“失败…”，不只靠颜色 |

### 组件树

```text
AgentActivityTimeline (full)
├── AgentActivityGroup (consecutive tools)
│   └── TraceCollapsible
│       └── Trace
│           └── AgentToolRow
├── AgentReasoningRow
├── AgentMessageRow
├── AgentPhaseRow
└── AgentStatusLine
```

`AgentWorkSummary`（compact）复用同一批行组件，只改变数据选择：

- 最新 1 段思考默认展开；更早最多 2 段折叠（共 3 段）。
- 最近 8 次工具，单行摘要，不展开入参/输出。
- 最后一条 assistant 文本作为“模型结论”。
- 构建中 5 秒轮询；结束后停止。
- 顶部保留“打开构建详情与完整 Trace”链接。

### 组件接口（示意）

```tsx
interface AgentActivityTimelineProps {
  build: BuildStatus | null;
  messages: BuildMessages | null;
  live: boolean;
  connected?: boolean;
  streamError?: string;
  ended?: boolean;
  autoFollow?: boolean;
  heading?: string;
}

export function AgentActivityTimeline(props: AgentActivityTimelineProps) {
  // 内部使用 AgentActivityRows；full 支持工具组和自动跟随
  return <Trace>{/* AgentToolGroup / AgentReasoningRow / ... */}</Trace>;
}
```

页面只负责取数和传入构建状态：

```tsx
<AgentActivityTimeline
  build={build}
  messages={messages}
  live={active && !queued}
  connected={stream.connected}
  streamError={stream.error}
  ended={stream.ended}
/>
```

### 变体

| 变体 | 用在哪 | 数据 | 行为 |
| --- | --- | --- | --- |
| `full` | 构建详情「Agent 活动时间线」 | 构建消息 + SSE | 全部行、工具组、自动跟随、展开入参/输出、trace 下载；最多 200 条 |
| `compact` | 任务详情、规则与修复抽屉 | 最近构建消息 | 最新 1 段思考 + 更早折叠 + 最近 8 次工具 + 结论；不抢页面滚动；链接 full |
| `status` | 构建详情「构建阶段」、构建列表、最近构建 | 现有构建状态/事件 | 保持现有状态词、颜色和验证摘要；不展示模型活动，本轮不改 |
| `audit` | 请求日志 | 请求记录 | 保持表格，不套时间线；本设计不改 |

## 页面映射与术语

| 页面/入口 | 组件 | 变体 | 入口/出口 |
| --- | --- | --- | --- |
| 构建详情「Agent 活动」页签 | `AgentActivityTimeline` | full | 面板标题「Agent 活动时间线」；下载 trace；审批/验证区保持现状 |
| 构建详情「构建阶段」 | 现有事件面板 | 不改 | 进入 Agent 活动时间线 |
| 任务详情「Agent 活动摘要」 | `AgentWorkSummary` | compact | 打开构建详情与完整 Agent 活动 |
| 规则与修复抽屉「Agent 活动摘要」 | `AgentWorkSummary` | compact | 打开构建详情；规则版本/验证/样本操作不变 |
| 构建列表/最近构建 | 现有状态/结果徽标 | 不改 | 打开构建详情 |
| 运行详情 | 现有运行页 + 构建入口 | — | 说明本次运行不调用模型，链接到对应构建的 Agent 活动时间线；运行日志、请求日志、运行分析不变 |
| 请求日志 | 不改 | audit | 继续表格、筛选、搜索、分页 |

统一术语：

- 容器：**Agent 活动时间线**（full）、**Agent 活动摘要**（compact）、**构建状态/构建阶段**（status）、**请求日志**（audit）。
- 页面：**任务详情**是长期任务对象；**运行详情**是一次采集运行；**构建详情**是构建 Agent 会话。运行详情不生成模型或 worker 时间线，只提供构建入口。
- 事件：**思考**、**工具调用**、**模型结论**、**指令**、**阶段**、**审批**、**结果**、**错误**。
- 不用“修复摘要”指代所有构建摘要；修复构建也使用“Agent 活动摘要”，构建类型由 badge 表达。
- 状态：**运行中、成功、失败、已取消、已跳过、等待中**；不再混用“完成/已完成/结束”指同一状态。
- 不再使用“模型工作记录”“模型修复摘要”作为界面标题；历史文档中的这些词只作旧称。

## 交互、可访问性与性能

- 自动跟随只属于 full；compact 和 status 不改变页面滚动。full 中用户上翻超过 48px 暂停跟随，显示「回到最新」；新内容不抢焦点。
- 折叠状态按“页面 + 构建/运行 ID + 行 ID”存 `sessionStorage`；不写账本，不跨构建复用。
- compact 只在构建活跃时 5 秒轮询；full 使用现有 SSE；status 使用现有状态查询。
- `role="log"` 只用于 full；compact/status 用普通区域。当前活动用单独 `role="status"` 行。
- `TraceCollapsibleTrigger` 会把行渲染成带 `aria-expanded` 的 button；不要用 `div onClick` 重造。
- 状态必须写进标题（“正在运行…”“失败…”），图标 `aria-hidden`；不要只靠颜色。`TraceIcon` 已默认对辅助技术隐藏，`TraceTitle` 是可访问名称。
- `prefers-reduced-motion: reduce` 时，`Trace` 的 shimmer 已停止；自动跟随用即时滚动。
- 390/320：工具元数据换行，长 URL/命令在自身容器内滚动，不产生页面级横向溢出；compact 的思考预览最多 3 行。
- 性能：full 最多 200 条，行/组 `memo`；compact 最多 3 段思考 + 8 次工具；大输出只在 full 展开时渲染。首期不引入虚拟列表；超过 500 行再评估已有 `@tanstack/react-virtual`。
- 2026-12-02 修订：Markdown 改用 Streamdown 2.x + `@streamdown/cjk`，不再维护 `react-markdown` 自定义映射；当时不启用 Shiki 代码高亮分块，也不引入 `ai`/`@ai-sdk/react`。人工补充指令、全部展开和会话输入框见 [83](83-Agent对话时间线与输入提示词设计.md)。
- 2026-12-04 修订：代码块改为 L0／L1／L2／L3 + D 分级；围栏、`write` 和 `edit`／`patch` 使用精细 Shiki 分包补上行号和高亮；完整源码仍用 CodeViewer。见 [101](101-Agent时间线代码块分级与语法高亮设计.md)。

## 实施切片

- **Spike（已完成）**：复制 `trace.tsx` + `collapsible.tsx`，用真实构建 `build-3b21226d9d5d` 的 134 条记录做只读对照；1280/390/320、键盘、axe、依赖和 bundle 已记录。
- **Full 构建详情（已完成）**：新增 `AgentActivityRows` 和 `AgentActivityTimeline`；`BuildTimeline` 改为兼容包装，保留现有 props、SSE、自动跟随和 trace 下载；构建详情页签改为「Agent 活动」，面板标题「Agent 活动时间线」，页内工具栏保留「构建 Trace」下载。
- **Compact（已完成）**：新增 `AgentWorkSummary`，任务详情和规则抽屉共用；`BuildWorkSummary` 改为兼容包装；规则抽屉删除内联摘要，标题改为「Agent 活动摘要」。
- **Status/列表（未纳入本轮）**：构建列表继续使用现有状态/结果徽标和验证摘要，不展示模型活动；本轮只统一模型活动入口，避免把构建状态误当成 Agent 活动。
- **收口（已完成）**：保留 `BuildTimeline`/`BuildWorkSummary` 兼容名；删除 spike 开发路由；补 `THIRD_PARTY_NOTICES`；更新 `docs/41`、`docs/46`、`docs/61`、`docs/15`；1280/390 走查和文档导出。

不修改后端状态机、审批、验证、规则安装和导出契约。若需要更稳的 live → finished 行 ID，再单独评估给 trace tools 补 `call_id`；不作为首期前置。

## 迁移前 Trace spike（2026-11-30，已归档）

临时只读对照页曾使用真实构建 `build-3b21226d9d5d` 的 134 条记录（32 条思考、5 条文本、97 条工具），左侧 Trace、右侧当时的 `BuildTimeline`，两边读取同一份 API。正式迁移完成后该开发路由已移除；以下是当时的验收记录。

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| 依赖 | 通过 | 仅新增 `@radix-ui/react-collapsible`；`trace.tsx` + `collapsible.tsx` 为本地源码；未安装 `ai`/`@ai-sdk/react` |
| 1280 双栏 | 通过 | 两栏同高，无页面级横向溢出；旧版通过 `autoFollow={false}` 关闭自动跟随以便同屏对照 |
| 390 单栏 | 通过 | 两栏改上下排列，无页面级横向溢出 |
| 320 单栏 | 通过（局部滚动） | 页面无横向溢出；一个内联 code 在自身容器内超出，未撑破页面 |
| 键盘 | 通过 | 首个工具组按钮可聚焦；Enter 后 `aria-expanded` 从 true 变为 false |
| axe | 通过 | 组件测试 0 violations；沿用现有测试口径，关闭 `color-contrast` |
| 前端检查 | 通过 | 354 项测试、lint、typecheck、format:check、build |

证据在仓库外 `workbench/activity-trace-spike-20261130/`（`1280.png`、`390.png`）。

## 正式迁移记录（2026-11-30）

> 状态：2026-11-30 项目方已验收；兼容包装保留，后续按导入面清理。

- **构建详情 full**：`BuildDetailPage` 的「Agent 活动」页签使用 `AgentActivityTimeline`，面板标题为「Agent 活动时间线」；`BuildTimeline` 保留为兼容包装。页内工具栏为「构建 Trace」，保留两个 trace 下载入口。
- **任务详情 compact**：`WorkbenchTaskDetailPage` 使用 `AgentWorkSummary`；保留「Agent 活动摘要」标题、构建/模型/思考/更新元信息、最近 8 次工具和模型结论。
- **规则抽屉 compact**：`WorkbenchRuleDrawer` 删除内联「模型修复摘要」，改为嵌入 `AgentWorkSummary`，标题统一为「Agent 活动摘要」。
- **共享层**：`AgentActivityRows` 提供思考、工具、工具组、文本和状态行；full 支持工具组展开和失败默认展开，compact 只显示动词/目标/状态/耗时，最新思考最多 600 字。
- **入口标识**：任务详情页标题/面包屑为「任务详情」，运行详情为「运行详情」，构建详情为「构建详情」；任务详情描述显示目录路径，避免三个页面都用站点名后难以区分。工作台底栏的摘要页签统一为「运行摘要」，完整页面才是「运行详情」。
- **页面边距**：任务详情不再按 `/workbench` 全宽处理，改用与运行详情、构建详情相同的页面容器；1280 外沿内边距 32px，390 为 16px。
- **状态/列表**：构建列表继续使用现有状态/结果徽标和验证摘要；本轮不把构建状态伪装成模型活动。
- **运行详情**：新增「构建 Agent 活动」说明卡，明确本次采集运行不调用模型，并链接到该运行规则版本对应的构建（找不到完全匹配时回退站点最近构建）；运行日志、请求日志和运行分析不变。
- **兼容名**：`BuildTimeline`、`BuildWorkSummary` 仍导出，内部指向新组件；后续可删除或改为直接导入。

验证：

| 检查 | 结果 |
| --- | --- |
| 构建详情 1280 | 通过；Agent 活动时间线、构建 Trace、自动跟随和 trace 下载正常 |
| 构建详情 390 | 通过；页面无横向溢出，内部时间线有界滚动 |
| 任务详情 1280 | 通过；compact 思考/工具/结论和构建深链正常 |
| 任务详情 390 | 通过；无横向溢出，compact 行可读 |
| 运行详情 | 通过；说明本次采集运行不调用模型，并链接到对应构建的 Agent 活动时间线 |
| 页面边距 | 任务详情/运行详情/构建详情 1280 外沿 32px、390 为 16px；任务详情此前因 `/workbench` 前缀被误判为全宽页的 0px 边距已修复 |
| 外壳回归 | 新增 `pageShell.test.ts`：只有 `/workbench` 首页全宽，`/workbench/tasks/*`、`/tasks/*`、`/builds/*` 都走标准页面容器；新增 `scripts/check_frontend_shell.py`，用真实浏览器断言 1280/390 的容器 padding、max-width、横向溢出 |
| 骨架溢出 | Playwright 门禁发现运行详情加载骨架 `w-96` 在 390 下横向溢出；已改为 `max-w-full` 并复跑通过 |
| 规则抽屉 390 | 通过；无横向溢出，规则版本/验证/样本操作不受影响 |
| 浏览器控制台 | 构建详情无错误 |
| 前端检查 | 354 项测试、lint、typecheck、format:check、build |
| bundle | `AgentActivityRows` 共享块 180.95 kB／54.67 kB gzip（含 Markdown）；`AgentWorkSummary` 7.40 kB／2.89 kB gzip；构建详情页块 55.66 kB／16.40 kB gzip |

证据在仓库外 `workbench/activity-trace-spike-20261130/`（`production-build-1280.png`、`production-build-390.png`、`production-task-1280.png`、`production-task-390.png`、`production-run-1280.png`、`production-rule-390.png`）。

## 验收矩阵

| 场景 | 预期 |
| --- | --- |
| 同一构建在任务详情和构建详情打开 | 标题、状态词、工具动词和目标一致；compact 明确标注“最近”并链接 full |
| 构建运行中 | compact 5 秒更新；full SSE 更新；只有 full 自动跟随 |
| 构建结束/失败 | compact 显示结论或失败原因；full 失败工具默认展开；状态行一致 |
| 思考未开启 | 两个页面同一说明，不出现空白区或伪造思考 |
| 工具输出很长 | compact 只显示摘要；full 在行内滚动/展开，页面不横向溢出 |
| 规则抽屉 | 显示 compact Agent 活动摘要；规则版本、验证、样本操作不受影响 |
| 运行详情 | 显示「构建 Agent 活动」说明和对应构建链接；不生成 worker 或模型时间线 |
| 构建列表/构建状态 | 保持现有状态/结果徽标和验证摘要，不显示模型活动；不因本轮迁移改变 |
| 1280/768/390/320 | 工具元数据换行；回到最新可键盘到达；无页面级横向溢出 |
| 键盘/读屏 | 活动组、思考、工具详情、回到最新可 Tab；状态有文本；新内容不抢焦点 |
| live → finished | 行 ID、折叠状态和滚动位置保持；不跳变 |

## 风险与回退

| 风险 | 处理 |
| --- | --- |
| 复制源码与上游漂移 | 记录来源日期/URL；只复制需要的两个文件；补本地测试；升级时对照 registry diff |
| 令牌不匹配 | 用项目 `ink/line/surface/danger/warning/success` 覆盖；不引入全局 shadcn 变量 |
| `Collapsible` 依赖新增 | 增加 `@radix-ui/react-collapsible`（小依赖）；若拒绝，保留现有 `<details>`/button 实现作为回退 |
| 无障碍退化 | 使用 `Trace` 的 trigger/aria；状态写入标题；axe + 键盘走查；不只用颜色 |
| 200 条以上性能 | 首期限 200；`memo` 行/组；超过 500 再虚拟化 |
| 历史 trace 缺 `call_id` | 用稳定 index+timestamp；必要时后端补字段，不阻塞首期 |
| 迁移期间两套入口 | `BuildTimeline`/`BuildWorkSummary` 只保留兼容名，内部指向新组件；后续可删除包装并直接导入 `AgentActivityTimeline`/`AgentWorkSummary` |

## 待确认决策

| 编号 | 问题 | 推荐 | 替代与代价 |
| --- | --- | --- | --- |
| D1 | 是否采用 shadcn `Trace` 作为行原语 | 已采用；spike 通过后进入正式迁移 | 继续自研：可控但维护成本高；assistant-ui：运行时更重 |
| D2 | 构建详情标签是否从「日志与 Trace」改为「Agent 活动」 | 页签改为「Agent 活动」，面板标题「Agent 活动时间线」，保留 trace 下载 | 保留旧名：改动小，但术语仍混用 |
| D3 | compact 的思考展示 | 已实施：最新 1 段展开（最多 600 字）+ 更早最多 2 段折叠 + 最近 8 次工具 + 结论（共 3 段思考） | 全部折叠：首屏短但看不到当前思考；全部展开：页面过长 |
| D4 | 是否首期给 trace tools 补 `call_id` | 未补；用稳定 index+timestamp；出现跳变再补 | 首期补：ID 更稳，但增加后端改动和测试面 |
| D5 | 迁移完成后是否删除旧组件 | 已删除抽屉内联摘要；`BuildTimeline`/`BuildWorkSummary` 保留兼容包装，待导入迁移后删除 | 直接删兼容名：导入面更小，但本轮需要改更多文件和测试 |

## 参考

- shadcn/ui AI Elements 总览：<https://ui.shadcn.com/docs/ai-elements>（2026-11-30 读取；说明旧 `elements.ai-sdk.dev` 于 2026 年 11 月底停止，AI Elements 迁到 shadcn）
- shadcn/ui `Trace` 文档：<https://ui.shadcn.com/docs/components/base/trace>（行原语、状态、折叠、无障碍）
- shadcn/ui `Trace` registry 源：<https://ui.shadcn.com/r/styles/base-rhea/trace.json>（依赖 `cn` + `collapsible`）
- shadcn/ui `Chain of Thought`：<https://ui.shadcn.com/docs/ai-elements/base/chain-of-thought>
- shadcn/ui `Task`：<https://ui.shadcn.com/docs/ai-elements/base/task>
- shadcn/ui `Tool`：<https://ui.shadcn.com/docs/ai-elements/base/tool>
- assistant-ui 文档：<https://www.assistant-ui.com/docs>
- assistant-ui OpenCode runtime：<https://www.assistant-ui.com/docs/runtimes/opencode/overview>（experimental；需要运行中的 OpenCode server）
- Prompt Kit：<https://www.prompt-kit.com/docs>
- Ant Design X `ThoughtChain`：<https://x.ant.design/components/thought-chain/>
- CopilotKit：<https://docs.copilotkit.ai/>
- OpenCode `session-ui` 包（`private: true`，SolidJS）：<https://github.com/anomalyco/opencode/tree/dev/packages/session-ui>
- DeepSeek Harness：<https://github.com/deepseek-ai/deepseek-harness>（Cordis 插件架构；本轮只作参考）
- 现有实现：`app/frontend/src/features/activity/AgentActivityRows.tsx`、`AgentActivityTimeline.tsx`、`AgentWorkSummary.tsx`、`app/frontend/src/components/ui/trace.tsx`、`collapsible.tsx`；兼容包装 `app/frontend/src/features/sites/BuildTimeline.tsx`、`app/frontend/src/features/workbench/BuildWorkSummary.tsx`；投影 `buildTimelineModel.ts`
- 相关文档：[构建会话时间线设计](46-构建会话时间线设计.md)、[任务树与最近任务工作台设计](49-任务树与最近任务工作台设计.md)、[工作台规则与修复抽屉设计](61-工作台规则与修复抽屉设计.md)

## 调研限制

- spike 已在 Edge/Chromium 中按 1280/390/320 走查，并记录 bundle；未做人工读屏、真实 SSE 流式和 500+ 行虚拟化验证。
- 未逐一审计 Cursor、Claude Code、Devin 等闭源产品的内部实现；它们只作为交互语法背景，不参与选型。
- DSH 的结论沿用上一轮核对，本轮未重新跑其 WebUI；因此只列为参考，不作为依赖。
- Ant Design X 的许可依据 npm 元数据；正式引入前仍需复核仓库许可文件。

## 2026-11-30 任务详情摘要移除

项目方确认任务详情中的 Agent 活动摘要为残次品，随后确认规则与修复抽屉的 compact 摘要也移除。任务详情和规则抽屉都不再请求构建消息，也不再显示思考、工具调用或助手结论；代码层删除 `AgentWorkSummary` 与兼容包装 `BuildWorkSummary`。构建详情「Agent 活动」页签保留完整时间线。本文前面关于“任务详情、规则抽屉 compact 摘要”的迁移记录和验收记录只说明当时状态，不再代表当前界面。
