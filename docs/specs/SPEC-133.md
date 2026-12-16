---
title: 运行分析控制面板按 web-chart-design 参考稿还原
spec_id: SPEC-133
document_type: spec
status: verified
owner: OpenCode
design: ../59-任务运行分析Tab设计.md
visual_review: 2026-12-16 实际入口走查 http://127.0.0.1:8765/tasks/web-78d8e8aa7d71?view=analysis（任务 web-78d8e8aa7d71，跨多天 PAUSED）。1280x900：查看单面板头/KPI 条/工具栏/设置内联三块/图例/整次运行图表/日期行/页脚/使用说明，打开时间范围弹层（最近/精确区间）、聚合桶宽弹层、切分图（4 张小表 + 共用滑条）、请求开启、绘制样式、框选缩放暂停提示、暗色主题；打开后弹层不遮触发器、不溢出，控制台 0 error。390x844 与 320x800：页面无横向溢出（overflow=-15px），设置默认收起；打开底部抽屉滚动到底，390 超时控件换行、320 聚合格栅逐项堆叠；抽屉内时间范围弹层为非模态浮层（aria-modal=false），Esc 先关内层再关抽屉；查看截图未见重叠/裁切。证据在仓库外 workbench/run-analysis-webchart-20261216/（geometry 截图、playwright-report*.json、desktop-full.png、desktop-range-open-v2.png、desktop-bucket-open.png、desktop-split-chart.png、chart-full-run-view.png、chart-full-run-tooltip.png、chart-split-view.png、chart-brushed-paused.png、desktop-dark-chart.png、mobile390-full.png、mobile390-settings-sheet.png、mobile390-range-in-sheet.png、mobile320-full.png、mobile320-settings-bucket.png）。
updated: 2026-12-17
---

# SPEC-133：运行分析控制面板按 web-chart-design 参考稿还原

> **状态（2026-12-16，verified）**：功能与验证门已完成，项目方 2026-12-16 验收通过。并行进行的代理健康检查（SPEC-132）等其他工作区改动未触碰、未纳入本切片。2026-12-17 文档收口：「纵观全局」沿用现有「整次运行」与服务端自动桶宽，不新增界面入口、接口或算法（口径见 [59](../59-任务运行分析Tab设计.md) 2026-12-17 增补段）。

## 用户结果

在任务详情「运行分析」概览中，图表控制收敛为一张参考稿式面板：头部状态与动作、内嵌 KPI 条、工具栏视图/线型/数值切换、桌面内联折叠设置区与窄屏底部抽屉、时间范围单触发器弹层（最近/精确区间互斥页签，按秒/分钟/小时/天分组预设，自定义时长+单位+派生预览）、聚合桶宽单触发器弹层（分组预设/自定义/应用/恢复自动与末桶收集进度胶囊、容器查询）、显示与动画设置（分图X轴仅分图出现、节点、线宽 1–5、落线/绘制/淡入、滚轮调窗与每格变化）、图例全选/半选/反选与胶囊、图表日期行/框选/滚轮/暂停提示以及使用说明。数据口径、接口与既有图表能力（每系列独立纵轴、常驻滑条、跨天标签、速率/累计、平滑均值、数据表）保持不变。

## 范围与非目标

范围：

- 新增分析领域组件：`TimeRangeControl`、`BucketControl`、`ChartDisplayControls`、`SettingsPanel`、`ChartPopover`、`SeriesLegend`、`SegmentedControl`、`useMediaQuery`；重组 `RunAnalysisPanel`；更新 `ThroughputChart` 动效与滚轮步进、字体令牌、框选遮罩语义类；扩展 `analysis.ts` 时间/预设/动画纯函数；`styles/index.css` 增加语义令牌化的弹层/图表/桶宽容器查询样式。
- 排版与契约：分析目录 DOM 与 ECharts 画布只用 12/14/16/20/24 字号；只使用语义颜色令牌；复用共享 `Tabs`/`Button`/`Checkbox`/`Switch`/`Input`/`Select`/`Badge`；移除 `RunAnalysisPanel` 原生 `<select>` 并收缩基线。
- 衍伸面：依赖（复用项目 ECharts 6.1 懒加载运行时与既有共享组件，无新依赖）；持久化（既有 `ecom.runAnalysisChart.v1` 新增 `bucketMode`/`manualBucketSeconds`/`animationStyle`/`wheelStep`，兼容旧 `bucketChoice`；暂停、缩放、草稿区间不保存）；禁用与回退（分图不足 2 条禁用并说明，请求日志不可用置灰并给原因，动画关闭或 reduce-motion 直接终态，无效时间/桶宽/手动桶宽大于窗口原位报错并保留原状态）；平台（桌面 32px 控件档、触屏 40px 档，<768px 设置抽屉，容器查询 560/300px 断点）。
- 文档：本 spec、[59](../59-任务运行分析Tab设计.md) 2026-12-16 与 2026-12-17 增补段。

非目标：后端接口与自动桶宽算法变更、指标口径变更、原生数据表迁 `DataTable`、跨运行对比、延迟图；共享索引 `docs/README.md`/`AGENTS.md` 不在本次范围（`docs/specs/README.md` 登记与 `docs/15-交接.md` 已验收记录于 2026-12-17 经项目方确认后补齐）。

## 验收条件

- AC-01 单面板：概览只呈现一张主面板（头、KPI、工具栏、设置、图例、图表、页脚数据表、使用说明）；KPI 条 4 列桌面/2 列窄屏，无页面级横向溢出。
- AC-02 设置折叠/抽屉：桌面默认展开且可收起/展开（`aria-hidden`、`inert`、高度 0）；<768px 默认收起，打开底部抽屉含遮罩/抓手/滚动/焦点圈定/Esc 关闭回焦；抽屉内二级弹层非模态，Esc 分层关闭。
- AC-03 时间范围：单触发器常显当前范围与实际起止；弹层互斥页签切换不应用；最近页按秒/分钟/小时/天分组并含全程与自定义时长+单位+派生预览；精确区间快捷填充、校验错误原位提示、应用回写并回显实际范围、返回最近恢复跟随；非法时长/桶宽冲突不改变原查询。
- AC-04 桶宽：自动/手动组头；桶宽触发器弹层只列当前范围有效档位，自定义数值+单位换算保持时长、预览桶数、应用即手动，手动锁定可恢复自动；末桶进度胶囊按 `progressbar` 显示 `已收/应到`；宽度 ≤560px 组头独占、300–560px 两字段同排、<300px 堆叠。
- AC-05 显示与动画：分图X轴仅分图模式出现；节点/线宽 1–5 生效；动画启用/关闭与落线/绘制/淡入三态，减少动效下禁用样式并说明；滚轮调窗开关默认关，关闭时页面正常滚动，开启后按每格变化（50%–95%）收放窗口并暂停跟随。
- AC-06 图例与图表操作：全选复选框含半选态、反选、系列胶囊 `aria-pressed` 与禁用原因；全部隐藏显示空态并可恢复；框选/滑条/滚轮/暂停提示/重置视角/日期行真实联动；轴与可见系列一一对应；tooltip 与数据表可读。
- AC-07 契约与字号：`lint`、`typecheck`、`design:check`（基线仅收缩）、`format:check`、`build` 与全量测试通过；分析目录无 10/11/13/17/18/22px 字号，无未登记原生 `<table>`/`<select>`，无硬编码颜色；ECharts 画布字号 12/14。
- AC-08 视觉与运行证据：1280x900、390x844、320x800 实际入口无页面级横向溢出；几何脚本 PASS；桌面/窄屏/弹层/分图/暗色截图逐张查看；控制台 0 项目错误；真实交互（时间预设/应用、桶宽手动/恢复自动、分图、绘制样式、滚轮调窗、框选暂停、Esc 分层）无报错。

## 任务与边界

| 任务 | 负责人 | 允许修改 | 不可修改 | 依赖 | AC | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 控件与面板重组 | OpenCode | `app/frontend/src/features/tasks/analysis/*`（除 `chartRuntime.ts`/`chartTheme.ts` 无需改）、`TaskDetailPage.test.tsx` 分析用例、`styles/index.css` 图表段、`design-contract-baseline.json`、`docs/59`、本 spec | 后端接口与状态机、共享 UI 组件契约、其他页面、共享索引/交接文件 | 既有 ECharts 懒加载运行时与 API | AC-01～AC-07 | 前端定向/全量测试、`npm run verify`、几何脚本 | 见验证记录 | VERIFIED |
| T-02 图表动效与交互 | OpenCode | `ThroughputChart.tsx`、`analysis.ts`、`analysis.test.ts` | ECharts 依赖与聚合口径 | T-01 状态 props | AC-05、AC-06 | 真实入口交互、暗色/分图/框选走查 | 见验证记录 | VERIFIED |
| T-03 文档与视觉记录 | OpenCode | `docs/59-任务运行分析Tab设计.md`、本 spec | 共享索引与交接文件 | T-01/T-02 | AC-08 | 文档链接/导出复核、截图逐张查看 | 见验证记录 | VERIFIED |

## 验证记录

- 前端全量：`npm run verify` 通过（`eslint .`、`tsc --noEmit`、`design:check` 10 个原生控件/8 文件均在基线且例外减少 1 条、`vitest run` 118 文件 792 项、`prettier --check`、`vite build`；RunAnalysisPanel chunk 约 96.3 kB / 27.6 kB gzip，ECharts 仍按需 chunk）。
- 定向行为测试：`TaskDetailPage.test.tsx` 37 项与 `analysis/*` 用例通过（含新用例：时间范围分组/精确区间应用/非法时长错误、自定义时长单位换算、桶宽预设/恢复自动、动画样式/滚轮每格变化/分图X轴条件显示、全选半选/反选、设置折叠、活动运行末桶进度与暂停跟随）；`analysis.test.ts` 覆盖秒/分/时/天换算、预设分组、桶数与线宽/步进/动画样式规范化。
- 几何与视口：`check_ui_geometry.py --base-url http://127.0.0.1:8765 --path "/tasks/web-78d8e8aa7d71?view=analysis" --viewports 1280x900,390x844,320x800` PASS（overflow=-15px，tables=0，3 个视口），截图在 `workbench/run-analysis-webchart-20261216/` 并逐张查看。
- 真实浏览器走查（Playwright Chromium，`reduced_motion=no-preference`）：1280 时间范围弹层高 753 位于触发器上方 8px、不遮挡触发器；整次运行返回 39 个 5 分钟桶并渲染主图 + 滑条；开启请求并切分图生成 4 张 458×150 小图 + 共用滑条，分图X轴出现；切回合图、精确区间“最近 6 小时”快捷填充并应用后触发器回到“固定区间”并回显 12-16 16:20:53 → 22:20:53；桶宽选 15 分钟后触发手动并回显、恢复自动回到 5 分钟；开启滚轮后滚轮使窗口由整次运行缩为约 9.16 天并出现暂停提示；框选拖拽改变日期行为范围内并出现“已暂停跟随”、重置视角可用；320 设置抽屉滚动到底桶宽/桶数逐项堆叠（容器 251px），抽屉内时间范围 `aria-modal=false`，两次 Esc 分层关闭（after_first=1，after_second=0）；桌面/移动/暗色交互全程控制台 0 错误。
- 未测/边界：真实触屏与读屏软件未走查；Firefox/WebKit 未复测；落线/绘制/淡入的逐帧观感与 `prefers-reduced-motion` 切换只在真实浏览器验证无报错与控制态，未做逐帧录屏；当前账本可用任务为 PAUSED，活动运行轮询与真实末桶推进由 JSDOM 合成的 RUNNING/partial 数据覆盖；暗色通过 `data-theme="dark"` 属性验证，未从全局主题菜单切换。
- 用户验收：2026-12-16 项目方在 8765 实际入口确认验收通过。2026-12-17 文档收口：项目方确认「纵观全局」类能力沿用现有「整次运行」与服务端自动桶宽，不新增界面/接口/算法；口径写入 [59](../59-任务运行分析Tab设计.md) 2026-12-17 增补段，本 spec 登记进 `docs/specs/README.md` 并在 `docs/15-交接.md` 记录已验收；文档链接、示例与导出复核通过。
