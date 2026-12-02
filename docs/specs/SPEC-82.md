---
title: 只读源码查看器切换 CodeMirror 6
spec_id: SPEC-82
document_type: spec
status: verified
owner: OpenCode
updated: 2026-12-02
design_doc: ../81-源码工作区设计参考.md
---

# SPEC-82 只读源码查看器切换 CodeMirror 6

## 目标

把规则 YAML、属性 JSON、商品描述源码和运行事件 JSON 的只读查看器从 Prism 逐行高亮切换为按需加载的 CodeMirror 6 只读视图，保留现有组件接口和复制、换行、行号行为，并补上查找、折叠和虚拟视口：

- 规则源码、属性 JSON、描述源码和事件 JSON 共用同一个只读查看器。
- CodeMirror 运行时只在查看器挂载时加载，不进入规则源码路由首屏 chunk。
- 原有复制、换行、行数、只读标识和无障碍标签不回退。
- JSON、HTML 和 YAML 默认显示美化视图，工具栏可切回源码；YAML 美化为显示层，不写回、不改变哈希。
- 默认阅读浅色主题，可在阅读浅色／高对比之间切换并记住选择。
- 编辑器加载失败或内容超过保护阈值时回退纯文本，复制仍可用。
- 不开放编辑、保存、校验或执行。

## 非目标

- 不提供应用内 YAML 编辑、保存或校验；编辑仍走 Agent 构建或多轮对话。
- HTML 语法包按需加载，不影响 JSON/YAML 查看器；商品描述的 HTML 源码高亮标签，但不渲染为页面内容。
- 不改变规则源码 API、规则归属、构建归属或运行合同。
- 不把源码正文写入运行账本或导出 CSV。
- 不删除 `experiments/code-viewer-prototype/` 参考稿。
- Agent 时间线只在单个弹窗里打开工具入参/输出源码，不为每个展开行挂内联编辑器；build 阶段事件和 trace 下载不改为内联编辑器。

## 验收条件

| 编号 | 场景 | 完成判据 |
| --- | --- | --- |
| AC-01 | 只读查看器 | 规则 YAML、属性 JSON、商品描述源码和运行事件 JSON 显示行号、语法颜色（描述 HTML 按需加载 HTML 语法包）、折叠槽和只读标识；查找、换行、复制可用；无法通过界面编辑内容 |
| AC-02 | 懒加载与回退 | CodeMirror 独立 chunk 在查看器挂载后加载；加载期间显示纯文本；加载失败保留纯文本和复制，并提示降级 |
| AC-03 | 大内容 | 规则源码 512 KiB 上限内使用编辑器；超过保护阈值时降级纯文本，页面不冻结，复制不受影响 |
| AC-04 | 响应式与键盘 | 1280 和 390 宽度无页面级横向溢出；390 下代码工具栏只保留复制和“更多源码操作”，格式化/主题/查找/换行收进菜单；代码区可键盘滚动，查找面板可操作，触控目标不小于 40px |
| AC-05 | 回归与清理 | 前端测试、lint、typecheck、format:check、build 通过；Prism 依赖和旧 token CSS 已移除；文档链接和导出检查通过 |
| AC-06 | 真实页面 | 8765 用现有 bennytex 当前规则、商品描述和运行事件走查加载、颜色、查找、折叠、换行、复制和 390 布局；控制台无项目错误；未创建构建、运行或调用模型 |
| AC-07 | 美化与主题 | JSON/HTML/YAML 默认显示美化视图，工具栏可切源码/美化；阅读浅色为默认，高对比可切换并记住；YAML 美化为显示层，保留注释和键顺序，切回源码核对哈希原文；复制跟随当前视图 |

## 任务与边界

| 任务 | 内容 | 负责人 | 允许修改 |
| --- | --- | --- | --- |
| T-01 | 引入 CodeMirror 依赖，新增只读运行时、主题、语言和查找/折叠扩展；HTML 语言独立加载 | OpenCode | `app/frontend/package.json`、`package-lock.json`、`app/frontend/src/components/ui/codeMirrorRuntime.ts`、`codeMirrorHtml.ts` |
| T-02 | `CodeViewer` 改为懒加载 CodeMirror，保留复制、换行、行号、状态栏和纯文本回退；接入描述源码和事件 JSON；新增 JSON/HTML 格式化与主题切换 | OpenCode | `app/frontend/src/components/ui/CodeViewer.tsx`、`JsonCodeViewer.tsx`、`formatCode.ts`、`app/frontend/src/lib/codeTheme.ts`、`app/frontend/src/features/sites/ProductPreviewDialog.tsx`、`app/frontend/src/features/workbench/WorkbenchLogView.tsx`、`app/frontend/src/styles/index.css` |
| T-03 | 组件测试：加载、查找、折叠、换行、复制、CRLF、超大降级、描述源码、事件 JSON、格式化、主题、窄屏更多菜单 | OpenCode | `app/frontend/src/components/ui/CodeViewer.test.tsx`、`formatCode.test.ts`、`app/frontend/src/features/sites/ProductPreviewDialog.test.tsx`、`app/frontend/src/features/workbench/WorkbenchPage.test.tsx`、相关现有测试 |
| T-04 | 移除 Prism 依赖和旧 token 样式，确认无其他引用 | OpenCode | `app/frontend/package.json`、`package-lock.json`、`app/frontend/src/styles/index.css` |
| T-05 | 设计记录、spec 索引和交接页 | OpenCode | 本 spec、`docs/specs/README.md`、`docs/15-交接.md`、`docs/81-源码工作区设计参考.md`、`experiments/code-viewer-prototype/README.md` |
| T-06 | 8765 真实页面走查与证据 | OpenCode | 仓库外 `workbench/spec-82-code-viewer-20261201/` |

不修改规则读取 API、`RuleSourceViewer` 的查询契约、构建详情或任务详情的数据结构。

## 验证

前端：

```powershell
cd app/frontend
npm run lint
npm run typecheck
npm test
npm run format:check
npm run build
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

8765 真实账本：

- `n-62dad7956e09`：当前规则 `bennytex-fr-build@2026.11.23-2` 的 YAML。
- 工作台实时数据：bennytex 商品的“完整描述 → 源码”，检查 HTML 源码、阅读/源码切换和复制。
- 工作台运行日志：打开 bennytex 运行事件详情，检查原始 JSON、复制原始行和事件 URL。
- 属性 JSON 由现有 `AttributePreviewDialog` 组件测试覆盖；真实页面走查按可用商品预览入口补做。
- 1280／390 布局、查找、折叠、换行、复制、键盘滚动和控制台错误。

不调用模型、不创建构建或运行。

## 证据

- 前端 395 项测试、lint、typecheck、format:check、build 通过；`CodeViewer.test.tsx` 覆盖编辑器加载、查找按钮、CRLF 行数、超大降级、JSON 格式化切换、主题切换和窄屏更多菜单，`formatCode.test.ts` 覆盖 JSON/HTML 格式化和 YAML 不重排，`CodeViewerFallback.test.tsx` 覆盖运行时失败回退纯文本和复制，`ProductPreviewDialog.test.tsx` 覆盖描述阅读/源码切换和 HTML token 高亮，`WorkbenchPage.test.tsx` 覆盖事件原始 JSON，`AgentActivityTimeline.test.tsx` 覆盖工具入参源码弹窗。
- Vite 8.3.8 生产构建：`codeMirrorRuntime` 20.51 KB gzip，另有共享 CodeMirror 核心约 100.6 KB gzip；`codeMirrorHtml` 59.53 KB gzip，只在描述源码打开时加载；`CodeViewer` 4.92 KB gzip，`RuleSourceViewer` 路由 57.33 KB gzip；Prism 依赖和旧 token CSS 已移除。
- 8765 走查 `n-62dad7956e09`：规则源码的 CodeMirror 加载、语法颜色、行号、折叠、查找面板（只读时无替换项）、换行、复制；工作台商品描述“阅读/源码”切换、HTML 源码高亮、默认格式化视图和原始视图切换；运行日志事件详情的原始 JSON。工具栏可在阅读浅色／高对比之间切换，选择写入 localStorage。代码区可聚焦，`PageDown`／`Ctrl+End` 可滚动，输入不改变源码；390 下工具栏收为复制和更多菜单，菜单内可切换格式/主题、查找和换行；Agent 活动工具入参通过单个弹窗显示，1280 和 390 无页面级横向溢出，控制台无项目错误；未创建构建、运行或调用模型。
- 证据截图在仓库外 `C:\repos\ai-ecom-crawler-evidence\workbench\spec-82-code-viewer-20261201\`，包含规则源码、查找面板、描述源码和事件 JSON 的 1280／390 截图。
- 项目方在 2026-12-01 验收通过，包括 CodeMirror 查看器、HTML 高亮、默认格式化、浅色/高对比主题和窄屏更多菜单。

## 2026-12-02 修复：折叠留白与主题可辨识度

项目方在 8765 反馈并确认两处问题；本修复把 AC-07 的“高对比”具体化为深色高对比代码面板，工具栏和页面外壳保持浅色。

- 折叠留白：移除代码阅读区固定的 128px 最小高度，纯文本加载和降级视图仍保留自身最小高度；折叠后对话框、内嵌查看器和状态栏随可见内容收缩。
- 折叠横向滚动：CodeMirror 会把折叠前的长行宽度保留为内容 flex-basis；折叠时给编辑器标记 `data-folded="true"`，按可见行重算内容宽度，折叠长行后不再保留可拖到空白处的横向滚动条。
- 主题：阅读区改为深色高对比（深底浅字、深色行号槽、查找面板和折叠占位），页面外壳与工具栏不变；主题按钮增加 `aria-pressed` 和选中态，菜单显示“已开启”。
- 查找面板：输入框、按钮和标签统一为 12px，修复 CodeMirror 默认 70% 字号在深色面板中难以辨认的问题。
- 格式化边界：JSON/HTML/YAML 的按钮改为显示“美化／源码”并保留 `aria-pressed`；YAML 默认显示美化视图、可切源码，使用独立懒加载的 `formatYaml` 和 `yaml` Document round-trip，保留注释、键顺序、锚点和块样式；解析失败或超限回退源码，不写回、不改变哈希，决策见 [ADR 0038](../adr/0038-源码查看器显示层美化与源码视图.md)。新增 `yaml` 依赖，Vite 构建 `formatYaml` 96.14 KB raw / 29.97 KB gzip、`CodeViewer` 5.21 KB gzip。
- 验证：前端 425 项测试、lint、typecheck、format:check、build 通过；CodeViewer 组件测试用轻量 mock 隔离 `yaml` 依赖，真实 YAML round-trip 由 `formatCode`／`formatYaml` 单元测试覆盖。8765 用任务 `n-52cec807730a` 的空模板和 `build-9ab87f718a95` 的工具源码弹窗走查，修复前折叠后阅读区固定 128px 并保留约 77px 空白，修复后 1280 弹窗约 295→200px、阅读区 128→35px、横向内容宽度 4548→872px；390 弹窗约 248→209px、横向宽度 4548→330px；1280／390 无页面级横向溢出，工具栏保持 `#f8f9f5`、阅读区为 `#0d1117`，新页面加载后控制台无项目错误；未创建构建、运行或调用模型。

## 停止条件

- 需要开放编辑、保存或执行源码：超出本切片，另立设计。
- 需要修改规则读取上限、路径或返回整页 HTML：停止并报告。
- CodeMirror 在目标浏览器或真实数据上出现不可接受的卡顿、移动端不可用或控制台错误：停止并回退纯文本，记录复现条件。
- 同一失败重复两次或发现并行改动冲突：停下报告。
