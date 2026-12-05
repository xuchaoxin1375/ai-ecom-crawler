---
title: Agent 时间线视觉证据、累计耗时与回到底部
document_type: design-brief
status: accepted
updated: 2026-12-05
---

# Agent 时间线视觉证据、累计耗时与回到底部

## 用途与边界

本切片改进构建与任务详情的 Agent 时间线，解决三个用户可见问题：

- 构建 Agent 已保存商品页截图和商品图，但时间线只显示工具文本，看不到图片。
- 只能从结束状态行或构建事实里看耗时，运行中无法在时间线内持续看到累计时间。
- 时间线滚上去以后，头部“回到最新”离阅读位置较远；需要一个悬浮的回到底部按钮。

范围只覆盖构建 Agent 活动时间线的展示层和只读图片接口。不改变规则编写、主机验证、采集执行、模型调用或效率报告；不新增任意工作区文件浏览。

> 2026-12-04 更新：时间线新增专注模式，`focus=1` 时面板扩展到视口高度并滚到全局页眉下方；实现见[99](99-Agent时间线专注模式设计.md)。
> 2026-12-04 位置调整：视觉证据汇总从时间线滚动区末尾移到 Agent 对话卡片下方并保持默认展开；时间线内部只保留工具行内联图片，避免汇总缩略图占用固定对话视口。
> 2026-12-05 位置调整：属性审阅和视觉证据不再堆叠在 Agent 对话卡片下方，改为 Agent 活动内的“时间线／属性审阅／视觉证据”子页签，默认显示时间线；只有存在视觉证据或阻断原因时才出现“视觉证据”页签，属性审阅则在有分组或状态非完整时出现。时间线保持挂载，切换页签不会丢失滚动位置。构建详情和工作台任务详情采用同一结构。

## 决策

| 决策 | 选择 | 理由 |
| --- | --- | --- |
| 图片来源 | 构建工作区内的图片，汇总区优先 `out/evidence/visual/` | 路径和字段已有 `baseline.json` 契约，安全边界清晰；不从任意远程页面猜图片 |
| 图片出现位置 | 工具行内联 + Agent 活动“视觉证据”子页签 | 读取／截图动作在原位置展开图片；整次构建的汇总放进独立子页签，保留证据且不拉长时间线页面 |
| 图片清单 | 放进 `/api/builds/{id}/messages` 的 `visual_evidence`，并给工具项加 `images` | 与时间线同一份 SSE／轮询快照，不需要前端额外请求和状态同步 |
| 图片文件 | 汇总图走 `GET /api/builds/{id}/visual/{filename}`；工具行图片走 `GET /api/builds/{id}/file?path=...` | `<img>` 可直接加载，带 Cookie；接口只服务构建工作区内图片 |
| 耗时口径 | 构建墙钟累计 | 从 `started_at` 到当前，结束用 `elapsed_seconds`／`finished_at` 冻结；排队不计入 |
| 计时刷新 | 运行中前端 1 秒本地 tick | 不增加 API 频率；服务端已有的构建轮询继续更新状态 |
| 回到底部 | 时间线滚动区右下悬浮按钮 | 保持头部精简，移动端也有 40px 触控目标 |

## 数据流

```mermaid
flowchart LR
  W["构建工作区图片<br/>out/evidence/visual 等"] --> M["BuildManager.messages"]
  M --> P["/messages visual_evidence<br/>清单与汇总图片 URL"]
  M --> Q["timeline tool.images<br/>读取／截图动作图片 URL"]
  W --> I["GET /api/builds/{id}/visual/{file}"]
  W --> F["GET /api/builds/{id}/file?path=..."]
  P --> G["BuildVisualEvidence<br/>视觉证据子页签"]
  Q --> A["AgentImageRow<br/>工具行内联，默认展开"]
  I --> G
  F --> A
  B["build.started_at<br/>elapsed_seconds"] --> T["useAgentElapsed<br/>1 秒 tick"]
  T --> H["时间线头部累计用时"]
  S["滚动位置"] --> J["TimelineJumpButton<br/>回到底部"]
```

## 接口

`GET /api/builds/{build_id}/messages` 增加 `visual_evidence`：

```json
{
  "available": true,
  "status": "complete",
  "items": [
    {
      "kind": "screenshot",
      "name": "product-viewport.png",
      "url": "/api/builds/build-.../visual/product-viewport.png",
      "bytes": 105538,
      "content_type": "image/png",
      "modified_at": "2026-12-03T15:48:15Z"
    }
  ],
  "missing": [],
  "blocker": null,
  "review_status": "pending_manual",
  "baseline": {
    "product_url": "https://example.fr/p/1",
    "viewport": {"width": 1704, "height": 903},
    "expected": {
      "name": "Example Product",
      "price_amount": 799.0,
      "price_currency": "EUR"
    }
  }
}
```

- `status` 复用 `visual_evidence_status()`：`complete`、`missing`、`blocked`；工作区不可用时为 `unavailable`。
- 只扫描视觉证据目录内的 `.png`、`.jpg`、`.jpeg`、`.webp`、`.gif`，最多 20 张，单张最多 15 MB；不跟随符号链接。
- `baseline` 只保留 URL、视口、预期名称／价格／币种；不返回完整文件或其他工作区内容。
- 图片 URL 中的构建 id 和相对路径都做 URL 编码；文件名包含子目录时使用 `/` 分隔。
- 时间线工具项在识别到图片读取／截图后增加 `images`：
  ```json
  {
    "kind": "tool",
    "name": "read",
    "input": {"path": ".../product-viewport.png"},
    "images": [
      {
        "kind": "image",
        "name": "out/evidence/visual/product-viewport.png",
        "url": "/api/builds/build-.../file?path=out/evidence/visual/product-viewport.png",
        "bytes": 105538,
        "content_type": "image/png"
      }
    ]
  }
  ```
- `read` 动作看输入路径；`browse`／`screenshot`／`capture` 动作看输入和输出；`shell`／`execute` 只在输出含 `image:` 或 `saved` 时识别，避免把文件列表和清理命令当成读图。
- 每个工具项最多 4 张；只接受工作区内已存在、允许后缀且不超过 15 MB 的图片；符号链接和 `..` 解析后越界都跳过。

`GET /api/builds/{build_id}/visual/{filename}`：

- 只接受视觉证据目录内的图片后缀，拒绝绝对路径、盘符、`..`、反斜杠和空名。
- 解析后必须仍在 `out/evidence/visual/` 下；不存在的文件统一 404，不区分原因。
- 返回 `FileResponse`，带 `Cache-Control: private, max-age=60` 和 `X-Content-Type-Options: nosniff`。

`GET /api/builds/{build_id}/file?path=...`：

- 只服务该构建工作区内、允许后缀的图片；绝对路径和 `..` 越界、非图片后缀、超过 15 MB 统一 404。
- 工具行 `images` 使用这个地址；汇总区继续使用视觉证据接口。

## 界面

- 工具行内联：`read` 图片、`browse.screenshot`、成功截图命令等带 `images` 的工具单独成行，默认展开缩略图；点击图片打开大图弹窗。图片行不并入普通工具组，避免被折叠隐藏。
- 视觉证据汇总：构建详情和工作台任务详情都在 Agent 活动内提供“视觉证据”子页签，缩略图显示商品页截图和商品图，点击打开 Radix 图片弹窗。经典版和新版时间线共用这一入口，汇总不再在对话卡片下方重复出现。
- 阻断：`blocker` 非空但无图片时显示一条警告；有图片也有阻断时在缩略图下方补充说明。
- 对话面板高度：新版使用 `calc(100dvh - 2rem)`、最小 520px；经典版滚动区使用 `calc(100dvh - 14rem)`、最小 420px。不要用 82vh／900px 上限或 320px 内层高度承载长对话；空间不足时减少同屏辅助区块，不压缩阅读区。页面滚动与面板内滚动只选一个主归属。
- 累计用时：两个时间线头部状态徽标旁显示 `Timer` 图标和“累计 X 分 Y 秒”；运行中每秒更新，结束后冻结；排队时不显示。
- 回到底部：两个时间线滚动区右下角显示悬浮按钮，仅当用户离开底部时出现；点击平滑滚到底部并恢复跟随。移动端为图标按钮，`aria-label` 为“跳到时间线底部”。

## 失败与回退

- 图片清单读取失败：`visual_evidence` 返回 `missing` 或空列表，不显示“视觉证据”子页签，不影响工具行和时间线。
- 工具项图片路径不在工作区、后缀不支持或超过 15 MB：不附加 `images`，原工具行仍保留文本输出。
- 单张图片 404 或损坏：`<img>` 显示浏览器替代文本，不阻塞时间线；弹窗关闭后可继续阅读。
- 耗时字段缺失：回退到 `finished_at - started_at`；仍不可得时不显示计时，不显示 0 秒。
- 构建排队：不显示累计用时，避免把排队时间算作 Agent 工作。
- 回滚：移除 `visual_evidence` 字段、图片接口、图片组件、计时 hook 和悬浮按钮即可；不迁移账本、不删除已保存图片。

## 验收

- 后端测试覆盖汇总清单、工具行图片、图片响应、后缀限制和路径穿越。
- 前端测试覆盖工具行内联图片、缩略图、弹窗、阻断、空态、累计用时和悬浮按钮。
- 8765 用真实构建 `build-6da867b17452` 走查：成功截图命令行和两次 `read` 图片行动作内联显示图片；当时的对话卡片下方汇总仍完整；对话面板 1280 为 868px（日志 606px）、390 为 812px（日志 430px）；1280／390 无页面级横向溢出。2026-12-05 页签化后用 `build-skatepro.es-cd928d94b6d5` 复核：时间线、属性审阅（5 组）和视觉证据（2 张）可切换，1280 和 390 无页面级横向溢出。
- 运行中构建可看到累计用时的秒级变化；滚动离开底部后出现悬浮按钮，点击回到底部。
- 不调用模型，不改变 `runtime.llm_calls=0`，不修改规则或采集结果。
