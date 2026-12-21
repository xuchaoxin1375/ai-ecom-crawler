---
title: 工作台操作与进度复核返工
spec_id: SPEC-160
document_type: spec
status: verified
owner: Codex
design: ../137-工作台采集进度与操作反馈改进计划.md
updated: 2026-12-20
---

# SPEC-160 工作台操作与进度复核返工

基线 `d97932b`，承接 [A](SPEC-159A.md)、[B](SPEC-159B.md)、[C](SPEC-159C.md) 独立复核。操作员在暂停、继续、筛选和返回页面后应看到所选运行的实际阶段与可信计数。保留 HTTP、TanStack Query、现有后端接口与 [09 计数口径](../09-任务状态与计数契约.md)。不调整 Worker、引入新事件流或改变采集限速。

## 任务与边界

W 为 `app/frontend/src/features/workbench/`，L 为 `app/frontend/src/lib/`。以下各项按顺序实施。

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 运行、回执和快照 | Codex | VERIFIED | W 下 WorkbenchPage.tsx、WorkbenchRunTabPanels.tsx、workbenchLive.ts、workbenchPageModel.ts、useWorkbenchState.ts、useWorkbenchControl.ts、useWorkbenchProgress.ts 及其测试（含 WorkbenchPage.*.test.tsx），L 下 apiTasks.ts、api.test.ts |
| T2 退避和批量结果 | Codex | VERIFIED | T1 前端范围及 W 下 WorkbenchTaskDetailPage.tsx、workbenchPolling.ts、WorkbenchControlResults.tsx 与对应测试，L 下 apiWorkbench.ts |
| T3 证据与交接 | Codex | VERIFIED | experiments/perf 下 p1_control.py、p1_workbench.py，docs/specs 下本页、README.md、SPEC-159C.md，docs 下 15、116、137 |

## 验收

1. 历史运行筛出后不借用当前运行的计数或发起错误采样。离开页面再返回，树与最近列表同轮更新。新增候选可降百分比，排除数与有效、失败、已处理来自同一采样。
2. 从 0/2 更新到 1/3 后暂停，在途和结清后校准失败都不能退回 0/2。批量暂停第二项已结清时，延迟释放第一项触发的旧状态不得使第二项变回运行中。504 与 409 分别按未确认和明确拒绝处理。
3. 101 个可见 ID 混合失败，正常批继续更新，失败项退避且不连续触发整树校准。最近、分析与进度按约定退避，验证隐藏、恢复和切换。
4. 批量展示参考 `features/proxies/NodeTestResultsDialog.tsx`，复用 Dialog、DataTable、Button。改为运行编号与暂停结果，保留可重开入口。检查长列表、窄屏卡片、关闭与键盘操作。
5. 记录定向回归、隔离浏览器、几何与截图观察。实验脚本遇到空状态和意外终态需明确失败。修正原证据口径，按[性能计划](../137-工作台采集进度与操作反馈改进计划.md)区分功能复核与性能结论。回退可撤回本切片，无数据迁移。

## 验证记录

2026-12-21 验收复核原始浏览器场景、三种视口的回执弹窗记录与 `final-r1` 六个性能场景。当前前端 verify 874 项和 8765 工作台 1280×900 几何检查通过。托管长任务与时延补证见 [SPEC-161](SPEC-161.md#验证记录)。

2026-12-20，Windows、Python 3.13、Node 24、Chromium。基线 `d97932b`，最终构建 `dist/index.html` 的 SHA-256 为 `87a0d2e9827f67f315bc35a75d771c2304d725ed9b40befcc585e81f08328a55`。以下功能复测通过，后续性能补证见 [161](SPEC-161.md) 和 [163](SPEC-163.md)。私有证据根目录为同级 `ai-ecom-crawler-evidence/experiments/perf/p1-160/`，原始复核见同级 `p1-review-d97932b/review.md`。

### 功能复测

隔离页面使用生产构建和 `WorkbenchApiTests.client`，每例临时账本。浏览器请求在本机拦截，控制商品输入与 Worker 阶段。日志流被隔离，页面会提示日志读取失败，不能用这些用例证明日志流健康。日常 8765 入口只读。

| 复核项 | 操作与通过条件 | 最终观察与证据（私有目录下的同名脚本与文本） |
| --- | --- | --- |
| 历史运行 | 同一节点先结束 A，再启动有 1/3 进度的 B。选 A 后过滤掉 A | `historyUI` 保留 A 的编号、开始时间与 0 / —，采样请求不含 A |
| 暂停计数 | 从 0/2 更新到 1/3，暂停中保持约 2 秒。另一次在暂停结清时让树和最近列表均返回 503 | `pauseTest`、`rollbackTest` 各四次更新后观察均为树、列表 1/3，和独立详情一致 |
| 批量乱序 | 扣住第二个 POST 与第一个回执触发的旧状态。第二项已暂停再释放旧状态 | `race160` 三次观察均为已暂停，释放后 DOM 变化监听未见运行中。回归测试直接控制查询与回执先后顺序 |
| 提交结果 | 已受理的 POST 替换为 504，另测 202 后 GET 503 和明确拒绝 | `504` 提示结果未确认，`revUI` 提示已受理、状态待确认，继续确认后行状态收敛。409、网络失败和单次 POST 由 API 与页面回归覆盖 |
| 局部退避 | 合成 102 个活跃 ID，含 z100 的批持续 503 | `partial` 失败在 310、5374 毫秒，正常可见批在 340、2863、5373 毫秒成功。首屏分档前后批成员会变。另用测试时钟核对两档缺项冷却、连续失败和取消 |
| 最近列表 | 初次读取持续 503 | `recent503` 请求在 277、5296 毫秒，无额外 1 秒重试 |
| 排除数 | 两件待处理，新增一件 EXCLUDED | `exclude` 首个新样本显示 1/3、有效 0、失败 0、已排除 1，与详情一致 |
| 路由返回 | 等最近列表刷新一次，切到构建记录，新增 DONE 后返回 | `revisit` 返回后约 1.6 和 3 秒两处均为 1/3 |

### 构建和性能复跑

- 在 `app/frontend` 执行 `npm run verify`，lint、类型、设计、格式、构建和 125 文件 863 项测试通过，测试阶段 22.96 秒。搜索与阶段确认测试用可控时钟覆盖完整周期，不调高全局超时。两份实验脚本 Ruff 通过。针对等待函数与后台观察器另用 6+5 个受控输入验证空状态、终态与目标状态处理。
- 在仓库根执行下列命令，`runtime` 三项通过，六个隔离场景写入 `runs/final-r1/`，实验服务退出。`candidate-r1` 是添加无障碍标题前的预跑，不合并样本。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py runtime -k test_pause_settles_and_resume_requeues -k test_cancel_rejects_late_result -k test_worker_takes_over_expired_task -q
python -m uv run --project app --extra dev --frozen --no-sync python experiments/perf/p1_workbench.py --evidence-dir ../ai-ecom-crawler-evidence/experiments/perf/p1-160 --run-label final-r1 --rounds 3 --window-ms 6000
```

| 指标（毫秒，每类 3 次） | 逐次 | 中位 | 最慢 |
| --- | --- | ---: | ---: |
| 点击至暂停中 | 47.3、49.0、27.6 | 47.3 | 49.0 |
| 点击至已暂停 | 478.1、470.6、441.7 | 470.6 | 478.1 |
| 继续至排队中 | 29.3、35.1、33.6 | 33.6 | 35.1 |
| 继续至运行中 | 461.5、467.3、469.5 | 467.3 | 469.5 |
| 选中进度可见 | 465.3、525.4、1018.3 | 525.4 | 1018.3 |
| 其他可见进度 | 1429.6、1900.8、1411.3 | 1429.6 | 1900.8 |

`phase` 为本机托管 Worker，时钟探测 RTT 2.29 毫秒。该场记录 54 次 API 请求，含树 7、最近 7、轻状态 13、进度 8、详情 12、其他 7。`progress` 由合成写入驱动。`cost` 各 6 秒，活跃 13 次（进度 8、状态 3、最近 1、其他 1），空闲 4 次，模拟隐藏 0 次。`batch` 三项持续暂停中，快速窗口后轻状态间隔恢复至 2341.6 毫秒。`external` 外部启动至排队行 1497 毫秒，结束至完成行 1978 毫秒，摘要 1/1。`large` 300 节点仅一次树读取，进度更新 405.6 毫秒。

同类 n < 20，P95 证据不足。只测至 DOM，后台观察器首次读到的时间不等于事务提交时间。未覆盖真实站点、长时间吞吐、CPU、SQLite 写等待、线上传输量与多页压力。后续交错对照见[分计划](../137-工作台采集进度与操作反馈改进计划.md#当前结论与下一轮)。

### visual_review

运行 `python -X utf8 -m uv run --project app --extra dev --frozen --no-sync python scripts/check_ui_geometry.py --base-url http://127.0.0.1:8765 --path /workbench`。补齐工作台一级无障碍标题后，1280×900 页面横向溢出 0，最近运行表 10 列通过。隔离批量弹窗使用 30 条合成拒绝结果，以下截图已逐张查看。

| viewport | 截图 | 观察 | 结果 |
| --- | --- | --- | --- |
| 1280×820 | `batch1280.png` | 两列表头与首行上下间距、左边界差和宽度差均为 0 像素。编号与原因对齐，长列表在弹窗内滚动，关闭按钮固定可见 | PASS |
| 390×844 | `batch390.png` | 卡片按编号与原因分行，焦点框可辨，无横向溢出 | PASS |
| 320×640 | `batch320.png` | 编号及原因可换行，标题无遮挡，底部关闭按钮可见 | PASS |

三个宽度均滚到第 30 项，Escape 关闭后焦点返回“查看暂停回执”，Enter 可重开。弹窗显示期间由回执汇总提供反馈，避免浮动提示遮挡标题。
