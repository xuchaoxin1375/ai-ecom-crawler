---
title: 监视模块（占用与运行开销）
spec_id: SPEC-130
document_type: spec
status: verified
owner: OpenCode
design: ../130-监视模块设计.md
visual_review: 8765 实际入口走查（2026-12-09，浏览器窗口 1704px）：页头与主机仪表/曲线、进程表（服务自身行）、工作负载统计格、存储表格与 Top 目录链接、孤儿预览区均已逐项查看；几何检查 1280x900 PASS（修复面板内表格粘性表头偏移后复跑通过），控制台 0 错误；2026-12-16 深度重构后 8765 三页签几何复跑 PASS 并实际点击清理预览
updated: 2026-12-21
---

# SPEC-130：监视模块（占用与运行开销）

> **状态（2026-12-16，implemented）**：用户已确认四项关键决策（独立页 `/monitor`、四维全量、只读＋链接＋安全清理、内存 5 分钟窗），已按 [130](../130-监视模块设计.md) 实现并完成 agent 侧自验，待项目方验收。2026-12-16 深度重构：后端监视逻辑抽到 `web/monitor.py`，账本计数改 SQL 聚合，树外登记进程 RSS-only，存储扫描失败保留上次结果并附 `error`；前端千行页面拆为壳层＋三页签组件与共享列定义／模型。共享文档（交接、规格索引、应用说明）已同步。

## 用户结果

打开面板侧栏「监视」即可回答“这程序现在占多少、花在哪”：主机 CPU／内存／磁盘近 5 分钟走势、服务自身与浏览器／OpenCode 子进程各自的 CPU 与内存、任务与构建的排队与槽位占用、以及账本／运行目录／构建工作区／归档／回收站／日志／规则的存储构成与最大目录。发现陈旧登记、过期租约、磁盘将满或孤儿浏览器 profile 时，页面给出带处理入口的提示，可直接重扫存储或预览确认后清理孤儿 profile。

## 范围与非目标

范围：

- 后端：进程组采样并入现有 5 秒采样与历史（历史点含服务自身／浏览器／OpenCode 等 RSS 键，供峰值复算）；监视逻辑放独立 `web/monitor.py`，`web/app.py` 只装配依赖与注册路由；账本状态／构建／陈旧租约计数走聚合查询；`GET /api/system/monitor`；存储扫描服务与 `storage`／`storage-scan` 接口（失败保留上次成功结果并附 `error`）；孤儿 profile 候选查找共用化与预览／清理接口（含 `data_cleanups` 审计）。
- 前端：`/monitor` 页面拆为壳层 `MonitorPage`＋三个页签组件与 `MonitorSection`／`monitorColumns`／`monitorModel`，四区、轮询策略、侧栏与命令面板入口、页眉标题（`app/pageTitle.ts`）、「资源与运行」页跳转链接；只读实例隐藏写动作。
- 衍伸面：依赖（复用既有 psutil 与前端图表运行时，无新增包）；启用与持久化（仅内存：采样环形缓冲与扫描缓存，重启清空）；停用与回退（删路由／入口／新接口／进程采样回调即可，无数据库迁移）；失败与边界（psutil 缺失降级为空进程区、扫描超限标截断、清理逐项复核）；文档与验收（设计文档、本 spec、8765 走查）。

非目标：持久化历史与告警、页内终止进程／热改槽位／强制回收租约、浏览器单进程明细、他机资源统计。

## 验收条件

- AC-01 入口可达：侧栏「监视」、命令面板、直达 `/monitor` 与「资源与运行」页跳转均可达；8765 实测渲染。
- AC-02 主机与进程：主机三项仪表与近 5 分钟曲线正常推进；进程表四行（自身／浏览器／OpenCode／其他）进程数、CPU 单核口径与 RSS 与采样一致，窗口峰值可由历史点复算；逐进程明细有 PID、分组、归属任务链接、树内外与登记状态，树外存活登记进程也列出；页面不提供停止进程动作，停止引导回任务／构建控制。
- AC-03 工作负载交叉核对：活动／排队计数、浏览器槽位占用、陈旧租约、登记按 kind 计数与账本一致；陈旧登记、树外登记、未登记浏览器、磁盘低位等提示按判据出现且链接可达。
- AC-04 存储构成：首次打开自动扫描一次；品类加总等于扫描总量，Top 目录与详情页可达，扫描中状态可见且不重复启动；失败时保留上次成功结果并显示错误；超限截断与失败计数如实标记。
- AC-05 安全清理：孤儿预览只列判据内候选；未确认拒绝执行；确认后复核删除并写审计、返回释放字节；活租约与新鲜目录不被误删（单测＋接口测试覆盖）。
- AC-06 降级与只读：psutil 不可用时进程区显示不可用且其余区正常；只读实例写动作隐藏或禁用并给出原因，后端写守卫照常拦截。
- AC-07 契约与几何：`design:check` 无新增原生控件例外；UI 几何检查 PASS；控制台 0 错误；1280 无页面级横向溢出。

## 任务与边界

| 任务 | 负责人 | 允许修改 | 不可修改 | 依赖 | AC | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 后端采样与接口 | OpenCode | `runtime/process_metrics.py`、`runtime/storage_scan.py`、`runtime/system_metrics.py`、`runtime/resources.py` 候选查找段、`runtime/store.py` 聚合计数段、`web/monitor.py`、`web/app.py` 依赖装配段、`schemas/openapi.json`、`tests/test_monitor.py`、`tests/test_web.py` 引用、`tests/run.py` 分组行 | 任务状态机、worker 清扫行为语义、登记表结构 | 既有采样器与 `cleanup_orphan_profiles` 判据 | AC-02～AC-06 | `test_monitor`、`test_web`、`test_feedback`、`ruff` | 见验证记录 | VERIFIED |
| T-02 前端监视页与入口 | OpenCode | `features/monitor/`、`lib/api.ts` 类型与请求段、`app/router.tsx`、`app/SidebarNav.tsx`、`app/AppShell.tsx` 标题段、`app/pageTitle.ts`、`app/commands.tsx`、`features/settings/RuntimeSettingsPage.tsx` 链接段 | 共享组件外观、既有页面布局、页眉收纳规则 | T-01 接口契约、`docs/120` 契约 | AC-01、AC-07 | 前端 verify、8765 走查、几何脚本 | 见验证记录 | VERIFIED |
| T-03 文档收口 | OpenCode | `docs/130-*.md`、本 spec、`docs/specs/README.md`、`docs/15-交接.md`、`docs/30-经验教训.md`、`docs/README.md`、`app/README.md` 接口与模块段 | 业务口径文档 | T-01/T-02 完成 | 全部 | 文档链接检查与导出复核 | 见验证记录 | VERIFIED |

## 验证记录

- 后端：`test_monitor` 14 项（进程归组、两次采样 CPU 增量与逐进程明细、主机采样合并进程组、失败降级、存储品类加总与 Top 条目、预算截断、孤儿判据四态、监视接口状态流转与未确认拒绝、登记归属合并与树外进程行、按所选子集清理并跳过已不符合判据的目标）通过；`api` 分组 481 项 OK；`runtime` 分组孤儿清理既有 4 项 OK（判据共用化后 worker 清扫语义不变）；`ruff check app` 通过；OpenAPI 快照已重生成（新增 5 条监视路径与清理 targets 入参），`test_feedback` 快照校验通过。
- 前端：`MonitorPage.test.tsx` 5 项（四区渲染与峰值复算、从未扫描自动触发一次、`ListTable` 表头排序交互、孤儿预览到确认清理全链路、只读隐藏写动作且不自动扫描）与 `commands.test.tsx` 计数同步通过；`npm run verify` 全门通过——115 个测试文件 769 项、`lint`／`typecheck`／`design:check`（无新增原生控件例外）／`format:check`／`build` 通过，主包 459.78 kB 无 500 kB 警告，`MonitorPage` 为独立懒加载 chunk。四张表初版用裸 `DataTable`，验收反馈后统一迁标准列表块 `ListTable`（本地排序、列显隐／密度／列宽偏好、粘性表头默认口径），行数 ≤20 不引入第三方网格。
- 真实接口探测（8765 真实账本与输出根）：`GET /api/system/monitor` 进程组可用（自身 PID 与采样一致）、登记与工作负载计数可读、无异常时提示为空；历史点新增 `browser_rss_bytes` 等四键；存储扫描 202 后约 66 毫秒完成，遍历 967 个文件，总量 182,495,938 字节与品类加总一致，最大运行目录与构建工作区可达详情页，孤儿预览真实根上候选 0。
- 浏览器走查（8765 重启对齐新代码后，`/monitor`）：页面标题「监视 · 电商采集」，直接打开即自动扫描并在完成后渲染存储两表（[storage scan]）；进程表显示服务自身行，工作负载显示活动／排队／槽位／陈旧租约与登记摘要，下载诊断包与重新扫描按钮可见。截图逐张查看：页头与主机区（仪表＋近 5 分钟曲线两点成线）、中段存储区（品类表、Top 目录表、已扫描徽标）均无错位。证据在仓库外 `workbench/monitor-20261209/`（几何截图）。
- 几何与控制台：`check_ui_geometry.py --path /monitor --require-tables` 首跑 FAIL（面板内表格粘性表头偏移 56px），四张表迁 `ListTable` 并重建后复跑 PASS（1280x900，overflow=-15px，tables=2），截图可见列表工具栏与排序图标，控制台 0 错误。证据在仓库外 `workbench/monitor-20261209/geometry-listtable/`。验收反馈后继续对齐表头解剖：四表补数字列宽基线（半宽面板身份列约占四成，`fillWidth` 等比缩放、拖动持久化，截图确认分隔符线可见且不裁切）、孤儿表加首列选择并按所选子集清理（前端测试走勾选→确认→`targets` 全链路，后端测试覆盖跳过已不符合判据的目标）；进程区增加逐进程明细只读表（登记归属反查、树外登记行），几何复跑 PASS 并截图确认明细渲染，证据在 `geometry-detail/`。最终结构按验收反馈改为三页签（总览／存储占用／清理维护，`?tab=` 写 URL）：组表与逐进程明细改全宽容器并按全宽重定基线、组表不切卡片，列对齐与基线规则同步写入 [120](../120-前端开发契约.md) 表格节；三路由几何复跑 PASS（清理页签预览前无表，按无表口径复跑通过），截图在仓库外 `workbench/monitor-20261209/geometry-tabs3/`。
- 深度重构复验（2026-12-16）：后端 `test_monitor` 17 项（新增 `describe_pids` RSS-only／孤儿 truncated／工作负载聚合与陈旧租约提示）、`test_web` 68 项、`test_feedback` 7 项（含 OpenAPI 快照）、`runtime` 孤儿既有 4 项、`ruff check app` 均通过；`api` 全组 484 项中 6 项失败均在既有 `test_subscriptions`（夹具时间 2026-12-08 超过 7 天保留期），与监视改动无关。前端 `npm run verify` 全门通过：117 文件 778 项（`MonitorPage.test.tsx` 7 项、`pageTitle.test.ts` 2 项），`lint`／`typecheck`／`design:check`／`format:check`／`build` 通过，主包 459.69 kB、`MonitorPage` 独立 chunk 21.47 kB。8765 实际入口：`/monitor` 与 `/monitor?tab=storage` 几何 PASS（1280x900，overflow=-15px，各 2 张表），`/monitor?tab=cleanup` PASS（无表口径）；实际点击「预览候选」返回空态「没有可清理的残留」，三页签可达，控制台 0 错误；截图与报告在仓库外 `workbench/monitor-20261216/`。
- 未测：真实浏览器进程组行（当前账本无运行中任务、登记表为空，浏览器组采样由单测假进程树与真实服务自身行覆盖，未在真实采集时看浏览器组数值）；孤儿清理在真实根上的删除路径（真实根候选为 0，由单测与接口测试覆盖，页面确认链路由前端测试覆盖）；只读实例的浏览器端写动作隐藏由前端测试覆盖，未另启只读实例走查。

## 本地验收复核

2026-12-21，基线 `2000207`。8765 监视 API 返回 200。隔离的可写与只读服务用 Chromium 复测三页签，核对账本排队计数、自动单次扫描和品类总量。可写实例确认后仅清理选中的过期目录，返回释放 128 B 并写入 `DONE` 审计，新目录保留。只读实例可以预览，扫描和清理控件禁用，未发写请求。1280 无横向溢出、控制台无错误，监视后端 17 项和 API 539 项通过。

浏览器截图与复跑日志见仓库外 `workbench/spec-workbench-acceptance-20261221/`。
