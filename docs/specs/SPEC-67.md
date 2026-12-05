---
title: 原网页预览与加载策略
spec_id: SPEC-67
document_type: spec
status: verified
owner: OpenCode
updated: 2026-12-05
design_doc: ../67-原网页预览与加载策略设计.md
---

# SPEC-67 原网页预览与加载策略

> 2026-12-05 调整：`source_link_mode` 默认改为 `tab`（新标签页），实时数据和 CSV 的商品页链接在 `tab` 模式下渲染为普通新标签页链接，不显示预览悬浮菜单；设置页可改回 `window`（应用内预览）。正文中历史默认值按此调整理解。

## 用户结果

操作者在工作台、任务详情、CSV、运行日志、失败样例和结果验收等位置点击来源页时，不再跳到浏览器新标签页，而是在应用内打开一个可拖动、可缩放的“原网页预览”窗口。窗口优先显示任务抓取时的页面存档；没有存档时通过任务、服务和系统出口抓取原网页，并自动选择内嵌实时页面或源码渲染。站点禁止内嵌、iframe 超时和地区出口限制都有明确原因、实际出口和手动切换入口。

## 非目标

- 不做完整浏览器壳、多标签、前进后退、下载、登录态同步或验证码处理。
- 不代理页面图片、CSS、字体和 JS 子资源；不保证像素级一致。
- 不做预览截图、OCR、视觉 diff 或服务端页面缓存。
- 不新增独立页面代理设置；页面源码抓取与商品图片共用现有预览出口设置。
- 不改变采集器、构建器、任务状态机、计数、限速、请求日志、规则版本、页面存档写入和导出。
- 不把预览内容写入任务账本、结果文件、存档或证据目录。
- 构建详情时间线里的任意 Markdown 链接、原图、trace、下载文件和规则文件不纳入本次入口替换。

## 前置与现状

- 来源页链接当前用 `target="_blank"` 打开新标签页，分布于商品预览、属性、CSV、实时数据、运行日志、失败样例、缺口样本、结果验收和建议入口。
- `image_proxy.py` 已有任务 → 服务 → 系统 → 直连的出口解析、公网地址校验和重定向限制；设置接口为 `GET/PUT /api/system/image-proxy`，设置键为 `image_proxy`。
- `runtime/archive.py` 已按 URL 的 sha256 和主机名保存 gzip HTML，默认根为 `out_root/archive`；任务输入 `task.input.archive` 记录归档配置。
- 任务代理在 `task.input.proxy`；服务代理来自 `serve --proxy` 或 `ECOM_FETCH_PROXY`。
- 前端已有 Radix Dialog、`Badge`、`Button`、`Toast` 和 `PreviewSettingsProvider`；没有浮动窗口或页面预览组件。
- 完整设计和取舍见[原网页预览与加载策略设计](../67-原网页预览与加载策略设计.md)和 [ADR 0035](../adr/0035-原网页预览与服务端抓取.md)。

## 推荐方案（第一切片）

### 后端

- 新增 `GET /api/page-preview`，参数 `url`、`task_id`（可选）、`source=auto|live|archive`（默认 `auto`）。
- 新增 `page_preview.py`：公网 URL 校验、出口尝试、HTML 抓取、X-Frame-Options／CSP 判定、HTML 清洗、存档读取和标题提取。
- 把图片代理里的公网地址校验抽到共享的 `net_guard.py`，图片与页面共用同一 SSRF 边界；图片接口行为和错误码不变。
- 初始策略：存档命中 → 源码渲染；站点头拒绝内嵌 → 源码渲染；探测经过代理 → 源码渲染；允许内嵌且探测直连 → 内嵌实时页面。
- 响应返回清洗后的 HTML，前端切换源码／内嵌不需要第二次请求。

### 前端

- 新增 `PagePreviewProvider`、`PagePreviewLink` 和 `PagePreviewWindow`：一个窗口一个目标，非模态，桌面可拖动／缩放，窄屏全屏。
- 新增 `getPagePreview` API 客户端；错误响应沿用仓库统一的 `{"error": {code, message}}` 结构，界面显示服务端返回的可读消息。
- 所有来源类链接换成 `PagePreviewLink`，保留 `href`、`target="_blank"` 和 `rel="noreferrer"`；普通点击拦截为窗口，修饰键点击保持浏览器新标签页。
- 在 Dialog 内打开来源页时先关闭宿主对话框；其余入口直接在页面上打开窗口。
- 窗口提供策略切换、存档／实时切换、重新抓取、在新标签页打开、关闭和底部状态栏。

### 配置与文案

- 设置页把「图片加载代理」改为「预览加载代理（图片与原网页）」，说明内嵌实时页面不走该设置；同一「列表与预览」卡片新增「商品页链接与图片默认行为」（`source_link_mode`：窗口预览或新标签页，默认新标签页）。接口、设置键和 JSON 形状保持兼容，只追加字段。
- 来源链接悬停约 220ms 显示“内部窗口预览／新标签页打开”菜单；普通点击按 `source_link_mode` 执行，修饰键点击和右键保持原生新标签页。
- 文档同步更新图片代理设计的“只处理图片”边界，并新增本设计、ADR 和 spec 的索引。

## 已确认与假设

- 窗口形态采用可拖动浮动窗口，不使用居中 Dialog 或右侧抽屉。
- 商品页链接悬停菜单与默认行为由服务端 `source_link_mode` 控制，默认新标签页；实时数据和 CSV 的链接在 `tab` 模式为普通链接，`window` 模式及菜单提供应用内预览。
- 覆盖全部来源类外链，不只商品来源页。
- 默认自动探测并切换，存档优先，实时抓取可手动选择。
- 页面源码抓取复用图片代理设置，不新增第二套代理配置。
- 存档查找允许使用服务默认 `out_root/archive` 中的同一 URL 快照；界面标注存档时间和写入任务，避免误认为当前运行抓取。
- 内嵌 iframe 使用浏览器本地会话并走浏览器直连；源码渲染使用服务端出口链且不携带 Cookie。
- 预览请求不计入任务请求计数、站点限速和请求日志。

## 约束与 Oracle

- 内嵌 iframe 必须禁止顶层跳转、弹窗、表单提交和下载；源码 iframe 必须禁用脚本。
- 服务端返回的 HTML 必须删除脚本、内嵌框架、插件、事件属性、refresh 和脚本 URL，并注入 `<base>`。
- 目标 URL 只允许公网 HTTP(S)，不接受 userinfo；每一跳重定向重新校验；响应上限 4 MiB、超时 20 秒。
- 出口顺序必须是任务 → 服务 → 系统 → 直连；指定模式不回退直连；相同代理只尝试一次。
- 预览不写账本、不写存档、不改变任务状态和导出。
- Oracle 是后端单元／接口测试、前端组件测试、真实 8765 走查、HTTP 状态、出口标签和截图，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 入口清单中的商品页链接显示“内部窗口预览／新标签页打开”菜单并标记默认项；普通点击按 `source_link_mode` 执行（默认新标签页），`tab` 模式下实时数据和 CSV 链接为普通新标签页链接；修饰键点击、右键和复制链接保持原生；`source_link_mode` 在系统设置和页内预览设置可保存并即时生效；关闭窗口后焦点回到触发点或主区域；同一时间只有一个窗口。 |
| AC-02 | MUST | 有抓取时存档时优先显示存档并标注时间／写入任务；可切实时再切回存档；无存档时不显示存档入口。 |
| AC-03 | MUST | 实时抓取按站点响应自动选择：X-Frame-Options／CSP 拒绝时直接源码渲染并显示原因；允许内嵌且探测直连时显示 iframe；探测经过代理时默认源码渲染并说明出口一致性。 |
| AC-04 | MUST | iframe 12 秒未加载或报错时自动切源码渲染；手动切换、重新抓取和“在新标签页打开”可用；错误状态保留可读原因和重试。 |
| AC-05 | MUST | 出口链按任务 → 服务 → 系统 → 直连；指定模式不回退；窗口底部显示实际出口、HTTP 状态、数据来源、时间和大小；日志不含完整查询串和代理凭据。 |
| AC-06 | MUST | HTML 清洗移除脚本、iframe／object／embed、事件属性、`base`、refresh 和 `javascript:` URL；源码 iframe `sandbox=""`；内嵌 iframe 不含 `allow-top-navigation`、`allow-popups`、`allow-forms`、`allow-downloads`。 |
| AC-07 | MUST | 私网、非 HTTP(S)、带账号密码和超长 URL 返回 400；非 HTML 返回 415；超限返回 413；重定向到私网被拒；不转发 Cookie／Authorization／Referer。 |
| AC-08 | MUST | 窗口可拖动、可缩放，窄屏全屏；Esc 只在窗口内关闭；1280／390 无页面级横向溢出、控制台 0 错误；打开 Dialog 时窗口不抢焦点。 |
| AC-09 | MUST | 后端 `api` 分组、ruff、OpenAPI 快照、前端 lint／typecheck／test／format／build 和文档检查通过；8765 加载新构建并走查真实站点、存档、禁用内嵌和代理场景。 |
| AC-10 | MUST | 工作台实时数据和 CSV 的缩略图／「图片」入口悬停显示“弹窗内预览／新标签页打开原图”，默认项复用 `source_link_mode`；窗口默认时普通点击打开商品大图，新标签页默认时普通点击打开原图；Ctrl／Cmd 点击始终打开原图；实时数据商品列显示完整图片 URL 和复制按钮，没有图片显示 `—`。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 设计确认 | OpenCode | `docs/67`、`docs/adr/0035`、本 spec | 生产代码 | — | 窗口形态、覆盖范围、策略和代理口径获确认 | 文档审阅 | 本页 | VERIFIED |
| T-02 后端抓取与清洗 | OpenCode | `app/src/ecom_crawler/page_preview.py`、`net_guard.py`、`image_proxy.py`、`web/app.py`、`app/tests/test_page_preview.py`、`test_image_proxy.py`、`app/tests/run.py`、`app/schemas/openapi.json` | 采集器、构建器、账本、存档写入 | T-01 | AC-05～AC-07 的后端部分通过 | `api` 分组、ruff、OpenAPI | `workbench/page-preview-20261129/` | VERIFIED |
| T-03 预览窗口核心 | OpenCode | `app/frontend/src/features/preview/**`、`app/frontend/src/lib/previewSettings.tsx`、`app/frontend/src/lib/api.ts`、`api.test.ts`、`app/frontend/src/app/AppShell.tsx` | 现有页面组件 | T-02 | 窗口、菜单、策略、拖动／缩放和错误状态可用 | 前端 test／lint／typecheck／build | 同上 | VERIFIED |
| T-04 入口替换 | OpenCode | 入口清单中的页面组件及其测试、`features/preview/ImagePreviewButton*`、`PreviewDisplaySettings.tsx`、`SystemSettingsPage.test.tsx`、`preview_settings.py`、`test_preview_settings.py` | 后端运行时、其它页面 | T-03 | AC-01～AC-04、AC-10 的入口和默认行为通过 | 前端 test／8765 | 同上 | VERIFIED |
| T-05 文案与文档同步 | OpenCode | 系统设置页、`app/README.md`、`docs/52`、`docs/67`、`docs/README.md`、`docs/specs/README.md`、`docs/15-交接.md` | 其它设计正文 | T-04 | 设置文案、接口说明和索引一致 | 文档链接与导出 | 同上 | VERIFIED |
| T-06 真实走查 | OpenCode | 仅证据目录 | 真实任务删除、真实模型、真实订单 | T-04 | AC-08／AC-09 走查通过 | 8765 + 截图 | `workbench/page-preview-20261129/` | VERIFIED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；本切片由同一会话顺序完成，完成后回报测试计数、8765 入口、未覆盖项和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 悬停菜单、默认项和单窗口状态 | `PagePreviewLink`、`PreviewDisplaySettings` | 组件测试 + 8765 | 菜单 DOM、默认 tab 新标签页走查 | PASS |
| AC-02 | 存档优先级、标注和切换 | `page_preview.py`、窗口来源切换 | 后端 + 前端测试 | 存档走查 | PASS |
| AC-03 | XFO／CSP 和出口默认策略 | `page_preview.py`、`PagePreviewWindow` | 单元 + 组件测试 | GitHub XFO API、允许内嵌站点走查 | PASS |
| AC-04 | 超时、手动切换和错误回退 | `PagePreviewWindow` | 组件测试（fake timers） | 截图 | PASS |
| AC-05 | 出口顺序、状态栏和日志脱敏 | `page_preview.py`、状态栏 | 后端测试 + 走查 | 出口标签截图 | PASS |
| AC-06 | 清洗规则和 sandbox 属性 | `sanitize_page_html`、iframe props | 单元 + 组件测试 | 断言 | PASS |
| AC-07 | URL、重定向、大小和类型边界 | `net_guard.py`、`page_preview.py` | 后端测试 | 测试输出 | PASS |
| AC-08 | 拖动、缩放、窄屏和焦点 | `PagePreviewWindow` | 组件测试 + 1280／390 | 截图 | PASS |
| AC-09 | 全量检查和真实入口 | 全仓 | 后端 `api`、前端五项、文档检查、8765 | `workbench/page-preview-20261129/` | PASS |
| AC-10 | 图片悬浮菜单、默认行为和图片 URL 字段 | `ImagePreviewButton`、`WorkbenchPage`、`TaskCsvPreview` | 组件测试 + 8765 | 图片菜单和 URL 字段走查 | PASS |

## 验证结果（2026-11-29）

- 后端 `api` 分组 221 项通过，其中 `test_page_preview` 22 项、`test_image_proxy` 10 项、`test_preview_settings` 4 项；OpenAPI 快照已重新生成；全仓 `ruff check app` 通过。
- 前端全量 333 项通过；`lint`、`typecheck`、`format:check`、`build` 通过。本切片的预览测试 21 项。
- 8765 已重启加载新后端和前端构建 `index-…`；走查 `web-5a6ef774c604` 的 bennytex 存档页 `31172`、`30617`，实时内嵌、商品弹窗打开来源页、拖动、缩放、390 全屏、Esc 关闭和焦点返回可用。
- `https://github.com/` 经 `/api/page-preview` 返回 `frame_block_reason=x-frame-options`；`https://www.bennytex.fr/9-dentelle` 命中存档；强制 `source=archive` 的不存在 URL 返回 `ARCHIVE_MISS`。
- 证据在仓库外 `workbench/page-preview-20261129/`：`archive-desktop-1375.png`、`archive-window-1280.png`、`live-frame-window.png`、`narrow-390.png`、`from-product-dialog-1375.png`。
- 项目方 2026-11-29 在 8765 验收通过；按反馈把图片菜单的“查看大图”改为“弹窗内预览”后确认。
- 提交 `96d5710` 已推送；GitHub Actions `docs` success（run 46278149928）、`app` success（run 46278149871）。
- 未覆盖：真实 XFO 站点的 UI 打开（XFO 由 API 和组件测试验证）、需要浏览器登录态的站点、页面子资源代理、真实挑战页、真实触屏 hover。
