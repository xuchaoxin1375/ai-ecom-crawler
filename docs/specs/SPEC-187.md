---
title: 任务详情数据预览表共享表格基线接入
spec_id: SPEC-187
document_type: spec
status: verified
owner: OpenCode
design: ../149-任务详情数据预览表共享表格基线接入设计.md
updated: 2027-01-01
visual_review: 2027-01-01 在 8765 实际入口（PID 5292，react 已挂载）走查普通任务 /workbench/tasks/n-ff444e03c9a6?view=data 与人工任务 /workbench/tasks/n-6927ed09828b?view=data，覆盖 1280×900、390×844、320×700、全屏、深浅主题与 reduced-motion，逐张查看 25 张截图并核对几何；发现并修复按钮高度不一致、筛选底部弹窗固定高度留白、通用记录固定列空标记、320 工具栏换行与卡片模式排序条问题后复跑；控制台 0 错误。
---

# SPEC-187 任务详情数据预览表共享表格基线接入

按 [149 设计](../149-任务详情数据预览表共享表格基线接入设计.md)，将任务详情「数据」页的两张采集数据预览表——普通任务的 `TaskCsvPreview`（CSV 表格预览）与人工任务的 `ManualRecordsPreview`（通用记录预览）——接入已落地的共享表格工作台基线，解决阶段一（SPEC-186）验收反馈中的工具栏混乱、缺少显示设置与筛选器入口、缺少吸底分页表尾问题。完成后两张预览表与阶段一一起重新走查验收。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 共享表格扩展 | OpenCode | VERIFIED | `app/frontend/src/components/ui/ListTable.tsx`、`TableFilterPanel.tsx`（新增）、`tablePreferences.ts`、`ToolbarInlineAction.tsx`、`TableDisplayOptions.tsx`、`ListTable.test.tsx`、`tablePreferences.test.tsx`、`tableWorkspaceComponents.test.tsx`、`app/frontend/src/styles/index.css`（筛选底部弹窗自适应高度） |
| T2 CSV 预览与宿主接入 | OpenCode | VERIFIED | `app/frontend/src/features/sites/TaskCsvPreview.tsx`、`TaskCsvPreview.test.tsx`、`DescriptionModeToggle.tsx`、`PreviewSettingsButton.tsx`、`taskResultRefresh.test.tsx`、`app/frontend/src/features/workbench/WorkbenchTaskDataTab.tsx`、`WorkbenchTaskDetailPage.test.tsx`、`app/frontend/design-contract-baseline.json` |
| T3 通用记录预览与排序扩展 | OpenCode | VERIFIED | `app/frontend/src/features/manual/ManualRecordsPreview.tsx`、`ManualRecordsPreview.test.tsx`（新增）、`app/frontend/src/lib/apiTasks.ts`、`apiTypes.ts`、`app/frontend/src/features/tasks/TaskDetailPage.test.tsx`、`app/frontend/src/features/workbench/WorkbenchPage.recent.test.tsx`、`WorkbenchPage.control.test.tsx`、`app/src/ecom_crawler/web/tasks_api.py`、`app/schemas/openapi.json`（排序参数快照）、`app/tests/test_web.py`、`app/tests/test_manual_runtime.py` |
| T4 文档、走查与验收记录 | OpenCode | VERIFIED | `docs/149-任务详情数据预览表共享表格基线接入设计.md`、`docs/specs/SPEC-187.md`、`docs/120-前端开发契约.md`、`docs/148-面板表格工作台基线升级与分档设计.md`、`docs/README.md`、`docs/specs/README.md`、`docs/15-交接.md`、`scripts/check_ui_geometry.py`（工作台任务详情 `?view=data` 的 tabpanel 识别修正） |

不在范围：阶段二/三的其他页面表格（`/tasks`、`/builds`、任务规则版本、监视、代理、弹窗表格）；数据库、导出格式与接口响应字段变更；采集/人工运行逻辑；选择列、批量浮条、快捷气泡、右键菜单、表格/卡片手动视图切换、列头值筛选、URL 查询同步；`SubscriptionUsagePage` 既有时间敏感失败（按用户决定仅记录、另立修复）。

## 验收条件

- **AC-01 范围与单卡外壳（MUST）**：`TaskCsvPreview` 与 `ManualRecordsPreview` 在所有宿主（`TaskDetailPage`、`WorkbenchTaskDataTab`、`WorkbenchPage` 下部通用记录页签与实时刷新）使用同一新结构且只渲染一层表卡；`WorkbenchTaskDataTab` 不再套第二层“数据预览”圆角卡片与说明；标题保持“CSV 表格预览”/“通用记录预览”，完整操作说明收入默认收起的 `InfoHint` 帮助入口，不再平铺多行；卡片头部展示来源运行/数据源/行数摘要；已清理、加载、空、错误状态保留并可访问。
- **AC-02 单行分档工具栏与更多操作（MUST）**：两表工具栏默认单行，按容器 `clientWidth` 分档（阈值实测并在实现记录写明）；wide/medium 行内保留搜索结果/匹配计数、内联搜索、筛选、显示选项与主操作；compact 下搜索收进筛选底部弹窗、显示选项/全屏/描述显示/预览设置/重置排序按档位收进“更多操作”；桌面更多为锚定气泡、窄屏为原生 dialog 底部弹窗；动作与内联入口同源互斥，点击先关闭浮层并回焦“更多”；全部控件复用共享 Button/SearchInput/Select 同高令牌，不再出现竖向堆叠按钮列或胶囊混排；`PreviewSettingsButton`、描述单行/换行、刷新、全屏与 `/` 搜索快捷键仍可达。
- **AC-03 显示设置与偏好（MUST）**：两表接入 `TableDisplayOptions mode="full"`、`useTablePreferences`、列序拖动、列宽拖动/键盘/双击最适合与每列/全部最适合；CSV `tableKey="task-csv-preview"`、通用记录 `tableKey="manual-records-${taskId}"`，保留旧列宽键 `.columns.v1` 语义，新增 `.visible.v1`/`.order.v1`；CSV 操作列固定粘右、不可隐藏、不可调宽/拖动，其余列可显隐排序；通用记录动态列在快照到达或切换运行后，新列补默认可见与默认宽度并追加到末尾，已保存显隐/列序/宽度按列名保留，未知列忽略，损坏/不可用存储回退默认；隐藏列在面板标注“（隐藏）”且禁用自适应；加载/空/已清理/通用记录自动卡片模式下禁用自适应并显示可见原因；隐藏当前排序列清除排序；显示选项在 compact 可从“更多”打开并回焦。
- **AC-04 筛选器、chips 与查询状态（MUST）**：两表工具栏提供“筛选”入口（`TableFilterPanel`，带已应用条件数徽标），条件不再常驻平铺；桌面锚定气泡、窄屏原生底部弹窗；面板采用草稿/应用语义：编辑不请求、应用提交并关闭回焦且回第 1 页、清除全部立即清空已应用条件并保持面板打开、Esc/点外丢弃草稿并回焦；CSV 面板包含关键词（保留“搜索 CSV 商品”可访问名与输入法/防抖/Enter 行为）、字段范围（共享 `Select`，替换原生 `<select>`，保留“搜索范围”）、缺图片/缺价格/缺描述多选与 `facets` 计数及“任一命中”说明；通用记录面板仅包含关键词与不支持字段范围/缺失筛选的口径说明，不渲染假字段；已应用条件以可移除 chips 显示，带“清除搜索与筛选”与 `匹配 M / 共 N` 精确计数；完整 URL 核查条保留；搜索/筛选/排序/每页条数变化回到第 1 页；不新增客户端伪筛选，筛选/搜索/分页/排序不写 URL。
- **AC-05 吸底分页表尾与横向滚动（MUST）**：两表移除手写分页，改用 `TableFooter` + `TablePagination` + `TableScrollbar` + `useStickyFooterHeight`；摘要显示范围（CSV 用“行”、通用记录用“条”）、总数与匹配数；每页条数 20/50/100 默认 20，切换回第 1 页并正确发送 `limit/offset`；页码/省略号/跳页夹取与单页隐藏跳页；匹配数变化导致页码越界时夹取到有效页；表卡 `overflow: clip`、表尾为表卡最后一个直接子元素，页面滚动进入可吸底区后 `sticky bottom: 0`、末尾归位且不遮最后一行；窄屏换行无页面横向溢出；横向代理滚动条仅溢出时显示并与表格滚动容器双向同步；通用记录自动卡片模式隐藏代理滚动条；CSV 全屏 footer 使用同一 `TableFooter`（`sticky={false}` 于固定底槽）。
- **AC-06 CSV 全屏同源（MUST）**：CSV 全屏 `FullscreenTableDialog` 头部只保留标题、来源/匹配摘要与关闭按钮，不再重复渲染动作列；正文复用同一工具栏、筛选器、生效 chips、URL 状态条与内部滚动表格；全屏与页内共享筛选/排序/页码/每页条数，列偏好经同一 `tableKey` 持久化后恢复；全屏内翻页/筛选/排序/显示选项生效并在关闭后于页内保持，关闭不重置页码、不额外请求、只挂载当前可见的一套表格 DOM；关闭与 Esc 回焦原入口；通用记录不新增全屏。
- **AC-07 排序与行操作（MUST）**：CSV 保留 5 个服务端排序键，表头 `aria-sort`、方向循环（升序→降序→默认）、非默认重置与隐藏排序列清除排序；通用记录通过后端 `tasks_api.py` 放宽人工任务 `sort` 校验支持按锁定输出列排序（未知列忽略并保持默认顺序；非人工任务保持 5 键白名单，非法值明确错误），前端 API 类型与客户端透传列名，表头可排序且默认不排序；CSV 行复制使用 `rowActionsColumn` 固定操作列与可见“操作”表头，保留复制商品页链接/商品名/整行 CSV、禁用原因与提示；通用记录不渲染空操作列；不新增快捷气泡、右键菜单、选择列与批量条。
- **AC-08 兼容与宿主回归（MUST）**：商品预览弹窗、属性详情弹窗、缩略图关闭占位与“图片”入口、`PreviewSettingsButton` 弹窗、描述换行本地偏好与全文弹窗、复制提示、完整 URL 核查、`live` 轮询/结束快照切换、已清理提示均保持；`WorkbenchTaskDataTab` 的数据维护/辅助数据/清理不受影响；`WorkbenchPage` 下部“通用记录”页签统计条与实时刷新保持；`TaskDetailPage` 数据页在人工/商品/发现/失败筛选分支保持；`ListTable` 新 props 默认行为与既有页面测试无回归；`design:check` 通过（`TaskCsvPreview` 原生 select 例外移除或基线同步更新）；无新增依赖。
- **AC-09 测试与验证（MUST）**：共享组件与偏好测试、两表交互测试、宿主回归测试、后端排序测试（`app/tests/run.py api -k test_csv_preview`、`manual` 相关用例）与 `ruff` 通过；`npm run verify` 与受影响后端检查如实记录（已知范围外 `SubscriptionUsagePage` 时间敏感失败不计入本切片回归）；8765 实际入口走查普通任务 `/workbench/tasks/n-ff444e03c9a6?view=data` 与人工任务 `/workbench/tasks/n-6927ed09828b?view=data` 的 1280×900、390×844、320×700 及 `TaskDetailPage` 入口，逐张查看截图并记录观察（工具栏分档与更多、筛选面板/chips、显示选项三页签、列序/列宽/最适合、排序/重置、吸底表尾/每页条数/代理滚动条、全屏同源、深浅主题与 reduced-motion 抽查、控制台 0 错误）；运行 `check_ui_geometry.py` 覆盖两个数据预览路径并记录结果。
- **AC-10 文档与验收边界（MUST）**：更新 `docs/149`（转 accepted）、`SPEC-187` 验证记录、`docs/120` 组件表（`TableFilterPanel` 与 `ListTable` 扩展用法）、`docs/148` 范围说明（两张预览表移出 backlog 并指向 149/187）、`docs/README.md`、`docs/specs/README.md`、`docs/15-交接.md`；文档链接、示例与导出检查通过；阶段一整体验收在 SPEC-186 与 SPEC-187 都通过后记录，不把本切片写成整个面板表格基线完成。

## 验证方式与证据

- 前端定向：`npm --prefix app/frontend test -- src/components/ui src/features/sites/TaskCsvPreview.test.tsx src/features/manual/ManualRecordsPreview.test.tsx src/features/workbench src/features/tasks/TaskDetailPage.test.tsx`；提交前 `npm --prefix app/frontend run verify`。
- 后端：`python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -k test_csv_preview`、`... app/tests/run.py manual -k test_manual`、`python -m uv run --project app --extra dev --frozen --no-sync ruff check app`。
- 几何与真实入口：`python -X utf8 -m uv run --project app --extra dev --frozen python scripts/check_ui_geometry.py --base-url http://127.0.0.1:8765 --path "/workbench/tasks/n-ff444e03c9a6?view=data" --path "/workbench/tasks/n-6927ed09828b?view=data" --viewports 1280x900,390x844`；截图与观察记录保存在仓库外 `workbench/spec-187-ui-<日期>/`。
- 文档：`python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、`python scripts/export_docs.py`、`python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip`。

## 验证记录

2027-01-01 完成实现与本地验证，2027-01-01 用户验收通过（阶段一 SPEC-186 与 SPEC-187 一并收口）。证据目录：`C:\repos\ai-ecom-crawler-evidence\workbench\spec-187-ui-20270101\`（`walkthrough.py`、`walkthrough.json`、`shots/` 25 张截图、`geometry.json`、`verify.log`、`tests-excluding-unrelated.log`、`backend.log`）。

| 检查 | 命令或入口 | 结果 |
| --- | --- | --- |
| 前端静态与构建 | `npm run lint`、`npm run typecheck`、`npm run design:check`、`npm run format:check`、`npm run build` | 全部通过；`design:check`：features 中 9 个原生 table/select 分布在 7 个文件，均在基线内，`TaskCsvPreview` 的原生 `<select>` 例外已移除 |
| 前端全量测试 | `npm run verify` | 134 个文件 984 项：983 通过、1 失败。唯一失败为范围外既有时间敏感用例 `SubscriptionUsagePage.test.tsx`（与 SPEC-186 记录相同，本轮未修改该文件） |
| 其余前端测试 | `npx vitest run --exclude src/features/builds/SubscriptionUsagePage.test.tsx` | 133 个文件 964 项全部通过；新增/扩展测试位于 `ListTable.test.tsx`、`tablePreferences.test.tsx`、`tableWorkspaceComponents.test.tsx`、`TaskCsvPreview.test.tsx`、`ManualRecordsPreview.test.tsx` 与既有宿主回归测试 |
| 后端与契约 | `app/tests/run.py api -k test_csv_preview`、`app/tests/run.py manual -k test_next_link_run_records_csv_json_and_exports`、`app/tests/run.py api -k test_openapi_exposes_feedback_contract`、`ruff check app` | 全部通过；人工记录按 `标题` 降序排序与未知列回退默认顺序通过；CSV 非法 `sort` 返回 400 `INVALID_SORT`；`app/schemas/openapi.json` 已按新查询参数重新生成并通过快照测试 |
| 几何检查 | `python -X utf8 -m uv run --project app --extra dev --frozen python scripts/check_ui_geometry.py --base-url http://127.0.0.1:8765 --path "/workbench/tasks/n-ff444e03c9a6?view=data" --path "/workbench/tasks/n-6927ed09828b?view=data" --viewports 1280x900,390x844` | 4 项全 PASS：1280 两页各 1 表（运行 CSV 预览 12 列、通用记录预览 4 列）溢出 -15px（无横向溢出）、表头与首行对齐；390 CSV 1 表、通用记录 0 表（自动卡片）；控制台 0 错误。脚本修正了工作台任务详情 `?view=data` 被误判为需等待 `[role=tabpanel]` 的问题 |
| 文档检查 | `python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、`python scripts/export_docs.py`、`python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip` | 全部通过：352 个文件、3773 条链接可解析；示例检查通过；导出 364 个文件（约 5.83 MB），ZIP 复核一致 |

### 8765 实际入口走查

环境：`http://127.0.0.1:8765`，PID 5292，managed，账本 `workbench/model-pool-config-2026-11-24/tasks.db`；重启后后端排序校验生效、前端加载最新构建。走查只做只读操作（搜索、筛选、排序、显示选项、全屏、翻页、主题切换），未修改任务与运行结果。所有页面控制台 0 错误。

| 项目 | 视口 | 观察 | 状态 |
| --- | --- | --- | --- |
| 卡片外壳与标题 | 1280、390、320 | 两张预览表各只有一层表卡；`WorkbenchTaskDataTab` 不再套第二层“数据预览”卡片与说明；标题、信息帮助按钮、来源运行/数据源摘要在单行/窄屏换行内可读；旧多行说明收进 `InfoHint` | PASS |
| 单行分档工具栏与更多 | 1280、390、320 | 1280 工具栏单行，CSV 搜索/筛选/刷新/全屏/显示选项/更多与通用记录搜索/筛选/显示选项均 32px 同高同基线（y=106）；390 工具栏 40px 同高（y=126），CSV 搜索收进筛选底部弹窗，更多为底部弹窗（描述显示、显示选项、全屏、预览设置）；通用记录更多含排序分区与显示选项；320 在 <360px 隐藏行数文本（页脚保留范围统计）后筛选/刷新/更多保持单行且无页面横向溢出 | PASS |
| 筛选器与 chips | 1280、390 | CSV 筛选面板 420×317 锚定在工具栏下方，含关键词、字段范围（共享 Select）、缺图片/缺价格/缺描述（facets 计数与全部数据行口径说明）；输入 `Montaje` 点“应用”后请求带 `q=Montaje`，状态显示“匹配 637 / 共 6,512 行”，出现“关键词：Montaje”可移除 chip 与“清除搜索与筛选”，页脚同步“（匹配 637 行）”；390 为原生底部弹窗（宽度贴合视口、高度自适应、底栏应用可达）；通用记录面板只有关键词与不支持字段/缺失筛选的真实口径说明（无假下拉/假复选框），搜索 `Sofa` 应用后匹配计数与 chip 正常 | PASS |
| 显示设置与偏好 | 1280、390 | CSV 面板 360×599、通用记录 360×295 均在视口内；显示列/列顺序/列宽三页签可切换；CSV 固定“操作”列，其余 10 列可显隐排序；通用记录首列“名称”固定，其余列可切换；列宽页签显示当前宽度与范围、“全部自适应”/每列“最适合”及禁用态；390 从更多打开显示选项后可完成关闭并回焦；新旧 localStorage 键与旧宽度兼容由组件测试覆盖 | PASS |
| 排序与行操作 | 1280 | CSV 点击“价格”表头请求服务端升序，`aria-sort=ascending` 且出现“重置排序”；通用记录点击“现价”表头服务端升序并出现重置；通用记录自动卡片模式不渲染卡片顶部控制条，排序收进更多操作；CSV 操作列保持固定宽度、可见“操作”表头与单个复制菜单触发 | PASS |
| 吸底表尾与横向滚动 | 1280、390、320 | 两表改用共享 `TableFooter`：CSV 1280 表尾 67px sticky，顶部/滚动后 `bottom=900` 始终贴视口底部并在卡片末尾归位；390 与 320 表尾按宽度换行（CSV 390 高 167px、320 高 199px；通用记录 390 高约 166px、320 高 149px），包含范围摘要、每页 20/50/100、完整分页/省略号/跳页、横向代理滚动条槽位；CSV 表格内横向滚动，页面无横向溢出；通用记录 390/320 为 20 张自动卡片、无表格与卡片排序控制条 | PASS |
| CSV 全屏同源 | 1280 | 全屏弹窗只保留标题、来源/匹配摘要与关闭按钮；内部 1 张表，保留搜索、筛选、显示选项、每页条数、分页与底部固定表尾，不重复全屏按钮；关闭后页内保持页码/状态且无额外请求（组件测试覆盖） | PASS |
| 深浅主题与 reduced-motion | 1280、390 | CSV 与通用记录在 `data-theme="dark"` 下表头、工具栏、行分隔、chips 与 sticky 表尾对比可读；`prefers-reduced-motion: reduce` 下筛选气泡动画 `popover-in` 时长 `1e-05s`、过渡 `1e-05s`（正常 0.2s） | PASS |

### 走查发现与修复

- 390/320 触屏档位下筛选/刷新按钮为 40px，但 ListTable 的“显示选项/更多/重置排序”仍为旧 32px，工具栏基线不齐；统一为 `h-10 lg:h-8`（桌面 32px、触屏 40px），320 实测筛选/刷新/更多均为 40px 且 y 相同。
- 筛选底部弹窗沿用固定 660px 高度，字段较少时出现大段空白；为 `.table-filter-sheet` 增加 `height: auto`、`max-height: min(660px, calc(100dvh - 24px))`，弹窗高度收紧到内容。
- 通用记录列全部可隐藏时显示选项出现“固定 —”行；将首列设为固定身份列，显示选项显示“名称 固定”，并避免全部列被隐藏。
- 320 视口（内容卡片 273px）CSV 工具栏因行数文本 + 筛选 + 刷新 + 更多总宽超出而换成两行；在 <360px 隐藏工具栏行数文本（页脚仍有“第 1–20 行，共 6,512 行”范围摘要），宽度收紧后工具栏保持单行且无横向溢出。
- 通用记录自动卡片模式出现 DataTable 内置卡片排序下拉，违背“卡片等价入口收进更多操作”；卡片模式下列设为不可排序以隐藏内置控制条，排序改由“更多操作”的“排序”分区共享同一受控状态，并补组件测试。
- `taskResultRefresh.test.tsx` 期望表头保留“数据源 products.csv”文案；预览卡头部元信息统一显示“来源运行 … · 数据源 products.csv / manual_records”，保持旧断言与来源可读性。

### 已知边界

- 筛选、搜索、排序、页码与每页条数保留在组件内存中，不写入 URL（与现状一致）；列显隐/列序/列宽持久化在 localStorage（CSV `task-csv-preview`，通用记录 `manual-records-${taskId}`）。
- CSV 缺失筛选条件为服务端 OR 语义且不与其他字段组合成 AND/OR 表达式；通用记录仅支持服务端关键词检索与按锁定列文本排序，不提供字段范围/缺失筛选。
- 通用记录自动卡片模式沿用现有 `<560px` 行为，不新增手动表格/卡片切换；CSV 预览保持表格内横向滚动，无卡片视图；通用记录无全屏入口；两表不提供选择列、批量条、快捷气泡与右键菜单（只读预览无批量动作）。
- 当前 8765 账本最近运行与任务数据为既有真实数据（CSV 6,512 行、人工通用记录 59 条）；其他任务类型/空数据/错误态由组件测试覆盖；后端仅放宽人工 CSV 预览的 `sort` 校验并同步 OpenAPI 快照，无数据库与导出格式变化。
- 全量前端测试仍受范围外既有 `SubscriptionUsagePage` 时间敏感失败影响 1 项，其余 133 文件 964 项通过；未修改该范围外文件。

## 回退

按提交恢复 `ListTable`/`tablePreferences` 可选扩展、`TableFilterPanel`、两张预览表、宿主接线、后端排序校验与文档；无数据库迁移与数据变更，旧 localStorage 键保持兼容。
