---
title: 共享表格原语升级与工作台最近运行表试点
spec_id: SPEC-186
document_type: spec
status: verified
owner: OpenCode
design: ../148-面板表格工作台基线升级与分档设计.md
updated: 2027-01-01
visual_review: 2027-01-01 在 8765 实际入口（PID 13368，react 已挂载）以 1280×900、390×844、320×700 与 reduced-motion 走查工作台最近运行表，逐张查看 32 张截图并核对几何、无横向溢出与控制台 0 错误；发现并修复 4 项问题后复跑；截图、脚本与 JSON 记录在仓库外 workbench/spec-186-ui-20270101/。
---

# SPEC-186 共享表格原语升级与工作台最近运行表试点

按 [148 设计](../148-面板表格工作台基线升级与分档设计.md) 的阶段一范围，落地最新表格工作台基线的共享原语，并以工作台“最近运行”表作为工作台表档位试点。完成后继续阶段二、阶段三，整体目标在阶段三收口前不算完成。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 共享表格偏好与几何基础 | OpenCode | VERIFIED | `app/frontend/src/components/ui/tableGeometry.ts`、`columnResize.ts`、`ColumnResizeHandle.tsx`、`tablePreferences.ts`、`columnFit.ts`、`useColumnAutoFit.ts`、`useColumnOrderDrag.ts`、`DataTable.tsx`、`ListTable.tsx` 及对应测试 |
| T2 锚定气泡与三页签显示选项 | OpenCode | VERIFIED | `app/frontend/src/components/ui/AnchoredPopover.tsx`、`useAnchoredPopover.ts`、`TableDisplayOptions.tsx`、`BottomSheet.tsx` 及对应测试、`app/frontend/src/styles/index.css`（共享浮层动画/类） |
| T3 吸底分页表尾与横向滚动 | OpenCode | VERIFIED | `app/frontend/src/components/ui/pagination.ts`、`TableFooter.tsx`、`TablePagination.tsx`、`TableScrollbar.tsx`、`useStickyFooterHeight.ts` 及对应测试、`app/frontend/src/styles/index.css`（表尾/滚动条共享规则） |
| T4 工具栏分档与更多操作 | OpenCode | VERIFIED | `app/frontend/src/components/ui/toolbarTier.ts`、`useToolbarTier.ts`、`toolbarOverflow.ts`、`ToolbarMoreSheet.tsx`、`ToolbarInlineAction.tsx`、`TableToolbar.tsx`、`ListTable.tsx` 及对应测试 |
| T5 选择作用域与批量浮条 | OpenCode | VERIFIED | `app/frontend/src/components/ui/selection.ts`、`useRowSelection.ts`、`tableSelection.tsx`、`SelectionScopeMenu.tsx`、`BulkActionBar.tsx`、`DisabledReasonTip.tsx` 及对应测试 |
| T6 行操作列、快捷气泡与共享右键菜单 | OpenCode | VERIFIED | `app/frontend/src/components/ui/context-menu.ts`、`RowContextMenu.tsx`、`RowQuickActions.tsx`、`rowActions.tsx`、`DropdownMenu.tsx` 及对应测试 |
| T7 表格/卡片视图与详情面板 | OpenCode | VERIFIED | `app/frontend/src/components/ui/viewMode.ts`、`useViewMode.ts`、`ViewModeToggle.tsx`、`cardDisplayMode.ts`、`useCardDisplayMode.ts`、`CardDisplayModeToggle.tsx`、`CardDetailPanel.tsx`、`TableCards.tsx`、`DataTable.tsx` 及对应测试、`app/frontend/src/styles/index.css`（推开式抽屉让位类） |
| T8 工作台最近运行表试点接入 | OpenCode | VERIFIED | `app/frontend/src/features/workbench/WorkbenchPage.tsx`、`workbenchRecentColumns.tsx`、`workbenchMenus.tsx`、`workbenchPageModel.ts`、`WorkbenchPage.recent.test.tsx`、`WorkbenchPage.test.tsx`、`WorkbenchPage.control.test.tsx`、`WorkbenchPage.create.test.tsx` |
| T9 文档、回归与验收记录 | OpenCode | VERIFIED | `docs/148-面板表格工作台基线升级与分档设计.md`、`docs/specs/SPEC-186.md`、`docs/120-前端开发契约.md`、`docs/README.md`、`docs/specs/README.md`、`docs/15-交接.md` |

不在范围：阶段二/阶段三的页面表格与筛选原语（`/tasks`、`/builds`、任务规则版本、监视、代理、弹窗表格）；后端 API、数据库与导出格式变更；运行分析、CSV 预览、人工采集结果/预览、任务明细/请求日志、实时数据表等范围外表格；全局导航、页眉、侧栏与视觉主题改版。

## 验收条件

- **AC-01 共享偏好与存储兼容（MUST）**：`useTablePreferences` 统一管理列显隐、列顺序、列宽与既有密度/排序，保留旧键 `ecom.table.<tableKey>.visible.v1`、`.columns.v1`、`.density.v1`、`.view.v1` 语义；新增 `.order.v1`；读取损坏/未知值回退默认并夹取宽度；隐藏列保留相对顺序；支持按显示列/列顺序/列宽/全部恢复默认；旧页面在不传新 props 时行为与现有测试保持兼容。
- **AC-02 表头排序、列宽与列顺序（MUST）**：`DataTable`/`ListTable` 复用共享表头原语；可排序列有 `aria-sort`、方向切换与非默认排序的显式重置，隐藏当前排序列清除排序；无排序语义列无假控件；列宽拖动只改目标列并持久化，Enter 恢复默认；双击列宽分隔线按表头与当前页已渲染行计算最适合列宽（向上取整、夹取 min/max），与显示选项每列“最适合”一致；隐藏列标注“（隐藏）”且禁用，卡片视图与加载中禁用自适应并显示可见原因；列顺序支持表头整格拖动与面板上移/下移，触屏不启动拖动，拖列宽/列序不误触排序。
- **AC-03 三页签显示选项（MUST）**：`TableDisplayOptions` 以共享锚定气泡呈现显示列/列顺序/列宽三页签，默认显示列；操作说明默认收起并可切换；底栏当前页签恢复、恢复全部默认、完成均带图标且全默认时禁用；页签 `roving tabIndex` 与方向键/Home/End；`aria-haspopup="dialog"`、`aria-expanded`、面板可访问名完整；点外/Esc/完成关闭与回焦正确，点外不抢焦点；320/390 不越出视口；列宽页签显示当前宽度与范围、每列“最适合”与顶部“全部自适应”。
- **AC-04 吸底分页表尾与横向滚动（MUST）**：新增共享 `TableFooter`/`TablePagination`/`TableScrollbar`/`useStickyFooterHeight`；表尾含范围统计、每页条数与分页器（首页/末页常驻、省略号、跳页夹取、单页不显示跳页），是表卡最后一个直接子元素；表卡 `overflow: clip`；卡片整块在视口下方时表尾流内，进入可吸底区域后为 `position: sticky; bottom: 0`、不透明背景与安全区，滚到末尾归位、不遮最后一行；窄屏换行无横向溢出；代理横向滚动条只在溢出时显示并与滚动容器双向同步；批量浮条停靠表尾上方且不遮挡。
- **AC-05 工具栏分档与更多操作（MUST）**：`TableToolbar`/`ListTable` 与试点列表工具条按容器实际宽度分档（阈值实测），默认单行；次要动作收进“更多操作”，桌面锚定气泡、窄屏原生 dialog 底部弹窗；动作与内联入口同源互斥；无内容不渲染“更多”，单动作且无附加分区回放行内并隐藏“更多”；动作点击先关闭浮层并回焦“更多”，点外/Esc/遮罩回焦正确；窄屏搜索可收为图标按钮与底部搜索弹窗（采用时）；不把筛选字段平铺或塞进更多弹窗。
- **AC-06 选择作用域与批量浮条（MUST）**：表头/卡片本页动作只切换当前页可选项，文案与可访问名含“本页”与数量；工具栏常驻“选择范围”菜单，未选中可打开，提供本阶段支持范围内的全选/取消当前页、反选当前页及已选/筛选内外摘要（服务端分页表跨页选择暂不支持，菜单与文档须如实标注，不伪造全选）；批量浮条含已选摘要、反选当前页（N）、宿主动作与清除选择，停靠表尾上方，不推动行；窄屏只显示紧凑摘要与 44px“操作”按钮，按需展开锚定菜单并保留禁用原因与回焦；禁用动作可聚焦 `aria-disabled` 并显示唯一原因气泡，不与原生 `title` 重复。
- **AC-07 行操作列、快捷气泡与右键菜单同源（MUST）**：工作台试点操作列保留共享固定宽度、可见“操作”表头与单个“⋯”按钮（不再横排多个图标）；主标识悬停/聚焦在侧边临时弹出纵向快捷操作气泡（提示行、仅一条分隔线、图标文字动作），右侧→左侧→上下回退并夹取视口、portal 不被表格裁剪；右键菜单支持 `ContextMenu`/`Shift+F10`、方向键/Home/End/Enter/Esc 与回焦，不劫持输入框/链接/选区原生菜单；气泡、右键菜单、操作按钮、卡片与详情动作共用同一动作组、顺序、权限、禁用原因与处理函数并互斥；打开前后行高、列宽、滚动位置与勾选不变。
- **AC-08 表格/卡片视图、卡片密度与详情面板（MUST）**：工作台最近运行表采用断点默认+显式持久化覆盖的表格/卡片视图切换（默认窄屏卡片、桌面表格；显式选择刷新与跨断点保持；非法/存储不可用回退默认），所有宽度提供可达的“表格视图/卡片视图”控件；卡片密度简洁/详细独立持久化，默认简洁；简洁卡片不内联展开，经详情面板（宽屏 `>800px` 推开式右侧抽屉、窄屏模态底部弹窗）查看其余字段与操作，详细模式固定字段顺序展示全部业务字段并忽略显示选项；查看详情先退出面板再打开完整详情；只挂载一种视图，切换不丢搜索/排序/分页/选择/列偏好且不额外请求；卡片视图的排序、选择本页、显示选项、行操作、分页等等价入口统一收进所有宽度“更多操作”，不保留卡片顶部控制条。
- **AC-09 试点接入与业务回归（MUST）**：工作台最近运行保留单击选择联动、双击打开任务详情（任务树节点进任务详情数据页、未入树回退运行详情）、右键/更多操作动作、作用域分段（最近/运行中/已隐藏）与搜索、排序、列显隐/列宽偏好、轮询与实时合并、加载/空/错误状态；新增服务端分页（`limit/offset/total`，默认每页 20，可选 20/50/100，查询/作用域变化回第 1 页并同步 URL 或既有状态）；现有工作台测试与新增交互测试通过；页面无横向溢出。
- **AC-10 验证与文档（MUST）**：共享原语与试点新增测试覆盖 AC-01～AC-09 的关键路径；`npm run verify` 通过（见验证记录中的范围外既有时间敏感失败说明）；运行 `python -X utf8 -m uv run --project app --extra dev --frozen python scripts/check_ui_geometry.py --base-url http://127.0.0.1:8765 --path /workbench` 并记录结果；8765 实际入口 1280 与 390 走查后逐张查看截图记录观察（表头/首行衔接、列宽把手、工具栏与更多浮层、选择范围与批量浮条、行操作/快捷气泡/右键、分页表尾与卡片详情、深浅主题与 reduced-motion 抽查）；更新 `docs/120` 组件选择表登记新共享原语与用法，更新 `docs/README.md` 与规格索引/交接，文档链接、示例与导出检查通过。

## 验证方式与证据

- 前端定向：`npm test -- src/components/ui src/features/workbench/WorkbenchPage.recent.test.tsx`（按新增文件扩展）；随后 `npm run verify`。
- 几何检查：`python -X utf8 -m uv run --project app --extra dev --frozen python scripts/check_ui_geometry.py --base-url http://127.0.0.1:8765 --path /workbench`（表格/列表改动门禁）。
- 真实入口：`python scripts/serve_dev.py restart` 后打开 `http://127.0.0.1:8765/workbench` 走查最近运行表并核对控制台 0 项目错误；截图与检查记录保存在仓库外证据目录并在验证记录中列出路径。
- 文档：`python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、`python scripts/export_docs.py`、`python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip`。

## 验证记录

2027-01-01 完成阶段一实现与本地验证；初验反馈指出任务详情采集数据预览表未接入基线，补充 [SPEC-187](SPEC-187.md) 完成两张数据预览表后，2027-01-01 用户验收通过（SPEC-186 与 SPEC-187 一并收口）。证据目录：`C:\repos\ai-ecom-crawler-evidence\workbench\spec-186-ui-20270101\`（`walkthrough.py`、`walkthrough.json`、`shots/` 32 张截图、`geometry.json`、`verify.log`、`tests-excluding-unrelated.log`）；SPEC-187 验收证据在 `C:\repos\ai-ecom-crawler-evidence\workbench\spec-187-ui-20270101\`。

| 检查 | 命令或入口 | 结果 |
| --- | --- | --- |
| 静态检查与构建 | `npm run lint`、`npm run typecheck`、`npm run design:check`、`npm run format:check`、`npm run bundle` | 全部通过；`design:check`：features 中 10 个原生 table/select 分布在 8 个文件，均在基线内，未发现新增例外 |
| 前端全量测试 | `npm run verify`（`vitest run`） | 133 个文件 970 项：969 通过、1 失败。失败为范围外既有时间敏感用例 `src/features/builds/SubscriptionUsagePage.test.tsx`「renders windows, masked key and the current account」：fixture 的 `resets_at` 为 2026-12-08 至 2027-01-01T00:00:00Z，当前日期下相对时间显示「即将重置」，断言 `/后重置/` 不再匹配；该文件与 `SubscriptionUsagePage.tsx` 不在本 spec 修改范围，复跑仍失败，未修改该范围外测试 |
| 其余前端测试 | `npx vitest run --exclude src/features/builds/SubscriptionUsagePage.test.tsx` | 132 个文件 950 项全部通过；新增/扩展测试位于 `tableWorkspacePrimitives.test.ts`、`tableWorkspaceComponents.test.tsx`、`rowInteractions.test.tsx`、`tablePreferences.test.tsx`、`TableDisplayOptions.test.tsx`、`DataTable.test.tsx`、`ListTable.test.tsx`、`WorkbenchPage.recent.test.tsx` 及既有工作台测试 |
| 几何检查 | `python -X utf8 -m uv run --project app --extra dev --frozen python scripts/check_ui_geometry.py --base-url http://127.0.0.1:8765 --path /workbench --viewports 1280x900,390x844 --screenshot-dir <证据>/geometry --json <证据>/geometry.json` | `PASS 1280x900 /workbench overflow=0px tables=1 detail=0 (最近运行列表[10])`；`PASS 390x844 /workbench overflow=0px tables=0 detail=0`；`UI geometry: PASS (2 page/viewport checks)`；`console_errors` 为空 |
| 文档检查 | `python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、`python scripts/export_docs.py`、`python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip` | 全部通过：350 个文件、3757 条链接可解析；示例检查通过；导出 362 个文件、5784273 字节，ZIP 复核一致 |

### 8765 实际入口走查

环境：`http://127.0.0.1:8765/workbench`，`python scripts/serve_dev.py status` 显示 PID 13368、managed、前端 react 已挂载并刷新到新构建，账本 `workbench/model-pool-config-2026-11-24/tasks.db`，最近运行真实数据 2 条。走查脚本只做无副作用操作（展开面板/菜单/视图、当前页选择、排序、列偏好），未点击暂停、隐藏、清理、恢复等写操作。四轮走查控制台 0 错误。

| 项目 | 视口 | 观察 | 状态 |
| --- | --- | --- | --- |
| 表头与首行衔接、页面无横向溢出 | 1280×900、390×844 | 几何脚本 PASS；1280 表头高亮对齐、首行紧接表头、列分隔符 7 个；390 卡片视图无表格、无页面溢出；切回表格视图后横向溢出由代理滚动条承载（`overflow=501`，页面溢出 0） | PASS |
| 三页签显示选项 | 1280、390、320 | 1280 由“更多”打开，面板 360×447（x=908、y=202）在视口内；显示列/列顺序/列宽三页签可切换，列宽页签显示当前宽度/范围/每列“最适合”/全部自适应，底栏恢复按钮全默认时禁用；390 面板 360×443（x=18、y=100）；320 面板 296×455（x=12、y=68），页面溢出 0 | PASS |
| 工具栏分档与“更多操作” | 1280、390 | 1280 默认容器 720px 为紧凑档，次要动作收进“更多”锚定浮层，面板内“列表视图”“展示方式”“选择范围”“显示选项”分组正常；折叠侧边栏后中档工具栏内联显示“选择范围”“显示选项”，面板锚定在按钮下方；390 为原生底部弹窗（390×561），标题与关闭按钮 44px | PASS |
| 选择范围与批量浮条 | 1280、390 | 本页全选/半选表头与行复选框正常；批量条停靠表尾上方（桌面）并显示“已选 1 个运行 / 反选当前页（2）/ 暂停所选（禁用）/ 清理所选…/ 从最近隐藏/清除”；“选择范围”菜单显示已选/筛选内外计数、全选与反选当前页，底部标注“服务端分页仅支持选择当前页；跨页选择暂不支持”；390 显示紧凑摘要与 44px“操作”，展开菜单含禁用原因“所选没有正在进行的运行”与“清除选择” | PASS |
| 行操作列、快捷气泡与右键菜单 | 1280、390 | 操作列单个“⋯”与可见“操作”表头；主标识悬停弹出 260×371 portal 气泡（x=801、y=76）不被裁剪；右键菜单 248×363（x=822、y=271）；行“⋯”菜单、快捷气泡与右键菜单项顺序一致且禁用原因可见；390 卡片“⋯”菜单在视口内；快捷气泡在其他浮层/菜单打开时不再弹出 | PASS |
| 排序与列宽把手 | 1280 | 点击“状态”排序头，`aria-sort` 循环 `ascending → descending → none`，排序徽标同步显示“状态↑”；7 个列宽分隔符存在，宽度页签与列宽/列顺序偏好数据正常 | PASS |
| 卡片视图、卡片密度与详情面板 | 1280、390 | 1280 卡片两列、简洁卡片显示摘要字段与“更多字段与操作”；“更多”内可切换简洁/详细、排序与视图，切换详细后卡片展开全部业务字段；简洁卡片详情以推开式抽屉打开（x=920、y=56、360×844，位于页眉下方、关闭按钮可点击、页面溢出 0、标题两行均衡）；390 初始卡片、详情为模态底部弹窗（390×660，presentation=sheet，标题单行）；“查看详情”先退出面板再打开完整详情由组件测试覆盖 | PASS |
| 分页表尾与横向滚动 | 1280、390 | 1280 页脚显示“第 1–2 条，共 2 条”、每页 20 与分页器；表卡为 `overflow: clip`；横向溢出 180 时代理滚动条可见（18px 高，track scrollWidth 876 / clientWidth 711）；390 表格视图溢出 501 时可见；分页多页与跳页由 `WorkbenchPage.recent.test.tsx` 覆盖（45 条、第 2 页、每页 50） | PASS |
| 深浅主题 | 1280、390 | 以 `data-theme="dark"` 抽查表格、更多浮层与窄屏卡片，文字、边框、选中态与浮层对比可读，无布局位移 | PASS |
| reduced-motion | 1280 | `prefers-reduced-motion: reduce` 下更多浮层动画 `popover-in` 时长 `1e-05s`、过渡 `1e-05s`（正常模式 0.2s），面板立即可用 | PASS |

### 走查发现与修复

- 推开式详情抽屉原 `inset: 0`，顶部标题与关闭按钮被固定页眉（`z-50`、56px）遮挡，关闭按钮无法命中；改为 `inset: var(--topbar-h) 0 0 auto`，抽屉位于页眉下方，标题可见且关闭按钮可点击。
- 卡片详情标题在 390 底部弹窗出现“更多字段与操 / 作”孤字换行；标题改为 15px 行高 20px 并启用 `text-balance break-words`，390 单行、抽屉内两行均衡。
- “更多”浮层“列表视图”分组内 `TableViewToggle` 自带“视图”标签被挤压成竖排两行；该分组隐藏内层标签，仅保留分组标题。
- 窄屏批量菜单反选说明出现“2 个个运行”重复量词；修正为“切换当前页 2 个运行的勾选状态”。同时在 320 走查中发现快捷气泡会覆盖已打开的非模态显示面板，`RowQuickActions` 的 `hasOpenDialog()` 扩展为识别 `dialog[open]`、`role=dialog/alertdialog/menu` 与 `.popover-panel`，并补充回归测试。

### 已知边界

- 服务端分页表选择只支持当前页，跨页选择暂不支持（菜单提示与文档已如实标注），需要后端只读快照接口后再扩展。
- 工作台最近运行未启用列值筛选，后端没有字段过滤参数；未做客户端伪筛选。
- 非模态浮层、批量条与详情面板沿用项目实色 `surface` 令牌，不默认启用毛玻璃，与技能默认基线的差异登记在 [148 设计](../148-面板表格工作台基线升级与分档设计.md)。
- 当前 8765 账本最近运行仅 2 条，真实入口覆盖默认单页与两行数据；多页分页、跳页夹取、省略号与每页条数切换由页面与共享测试覆盖；其他页面表格仍在阶段二/三范围，未在本阶段迁移。
- 范围外既有时间敏感失败 `SubscriptionUsagePage.test.tsx` 1 项导致 `npm run verify` 全量测试未全绿，其余构建、静态检查与 950 项测试通过；未修改范围外文件，等待用户决定是否另立修复。
- 本阶段完成不代表整体目标完成：阶段二（`/tasks`、`/builds`、任务规则版本与筛选套餐）与阶段三（监视、代理、弹窗表格）尚未执行。

## 回退

按提交恢复共享原语文件、`DataTable.tsx`/`ListTable.tsx` 兼容改动、工作台最近运行接入与测试、相关文档；不涉及后端与数据库变更，旧 localStorage 键保持兼容。
