---
title: 运行详情信息架构重组
spec_id: SPEC-71
document_type: spec
status: verified
owner: OpenCode
updated: 2026-12-21
design_doc: ../71-详情页信息架构重设计.md
---

# SPEC-71 运行详情信息架构重组

## 用户结果

运行详情首屏先回答“这次结果能不能用、缺什么、下一步做什么”：只保留一个状态主操作，结果／验收／运行分析／诊断四个顶级页签；构建来源收进诊断；技术事实不再占默认层；页头和「下一步」不再重复同一动作。规则版本在运行页内打开规则与修复抽屉，关闭后回到原运行，不切换到工作台。

本片只做运行详情，不改任务详情、构建详情和任务工作台底部面板。

## 非目标

- 不改任务详情 `/workbench/tasks/{node_id}` 和构建详情 `/builds/{build_id}` 的结构。
- 不改工作台底部运行面板、列表页、规则抽屉。
- 不改后端 API、任务状态机、计数口径、导出、清理、反馈和构建契约。
- 不新增数据库表、迁移或运行期数据格式。
- 不把运行分析、请求日志移出页面；只调整入口层级。
- 不改共享文件 `docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md`。

## 约束与 Oracle

- 现有路由 `/tasks/{task_id}` 和查询参数 `?view=data|quality|analysis|requests|detail` 保持可用；`?view=results` 继续映射到 `data`，无效值回到 `data`。
- 现有 `TaskNextActions`、`TaskCsvPreview`、`TaskItemsSection`、`FeedbackPanel`、`QualityExceptionsSection`、`TaskRequestLogSection`、`RunAnalysisPanel` 的数据源和 API 不变。
- 首屏状态主操作沿用现有判据：运行中暂停、暂停中继续、排队／草稿取消、终态失败或零结果新建运行、其余终态导出。
- 旧规则、非当前交付、过程数据清理和结果清理仍可见；同一屏只显示一个主提示，其余收进「其他提示」。
- 1280 和 390 为首要对照，390 无页面级横向溢出；页签键盘可达。
- Oracle 是现有前端测试、真实 8765 入口和可观察 DOM，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 运行详情首屏包含对象、状态、结果计数、停止原因、交付标记和一个状态主操作；页头不再出现与「下一步」重复的「续采此运行」「查看失败项」按钮。 |
| AC-02 | MUST | 桌面页签为「结果／验收／运行分析／诊断」，默认打开结果。`?view=analysis` 直接打开运行分析，`?view=requests` 与 `?view=detail` 分别打开诊断的请求日志与技术明细，`?view=quality` 打开验收。运行分析于 2026-12-09 按项目方反馈提升为顶级页签。 |
| AC-03 | MUST | 「结果」保留商品 CSV／网址明细和 `?items=failed` 失败项；「验收」保留结果验收、质量异常和反馈；「运行分析」保留图表，「诊断」保留请求日志和技术事实。 |
| AC-04 | MUST | 构建 Agent 活动不再作为页头下方整段；构建来源只保留在「诊断 > 技术明细」一行，并能打开构建详情。 |
| AC-05 | MUST | 旧规则、非当前交付、过程数据清理和结果清理同时出现时，只显示最高优先级提示；其余通过「其他提示」展开可见。 |
| AC-06 | MUST | 1280 和 390 无页面级横向溢出；页签支持方向键、Home、End；控制台 0 错误；8765 加载新构建并完成只读走查。 |
| AC-07 | MUST | 不改后端；前端 lint、typecheck、test、format:check、build 通过；文档链接和导出通过。 |
| AC-08 | MUST | 运行详情的「规则与修复」和旧规则提示里的「查看任务规则」在当前运行页内打开规则与修复抽屉，关闭后仍停留在该运行详情；不再跳转到 `/workbench`。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 运行详情页签与动作收敛 | OpenCode | `app/frontend/src/features/tasks/TaskDetailPage.tsx`、`TaskDetailPage.test.tsx`、`TaskNextActions.tsx` | 后端、任务详情、构建详情、工作台 | 无 | 顶级页签、诊断子页签、页头动作去重、下一步动作降为次操作、构建来源和技术提示回归通过 | `npm run lint`、`npm run typecheck`、`npm test`、`npm run format:check`、`npm run build` | 仓库外 `workbench/spec-71-run-detail-20261130/` | VERIFIED |
| T-02 真实入口验证 | OpenCode | 仅证据目录 | 业务代码 | T-01 | 8765 只读走查真实运行，1280／390 量测、页签键盘和控制台检查通过 | 浏览器走查 | 同上 | VERIFIED |
| T-03 规则版本页内抽屉 | OpenCode | `app/frontend/src/features/tasks/TaskDetailPage.tsx`、`TaskDetailPage.test.tsx`、`docs/61`、`docs/71` | 后端、工作台页面、`WorkbenchRuleDrawer.tsx` | T-01 | 页头「规则与修复」和旧规则提示「查看任务规则」均在当前运行页打开同一抽屉；关闭后回到原运行；不再跳转工作台 | `npm run lint`、`npm run typecheck`、`npm test`、`npx prettier --check`（改动文件）、`npm run build`、8765 走查 | 仓库外 `workbench/spec-71-run-detail-20261130/` | VERIFIED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；本 spec 完成后回报状态、测试计数、8765 入口和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 设计文档 L1 与现有状态判据 | `TaskDetailPage.tsx` | 组件测试 + 8765 走查 | `spec71-1280-result.png` | PASS |
| AC-02 | 设计文档页签重组 | `TaskDetailPage.tsx`、测试 | 深链接与页签测试 | `spec71-1280-result.png`、`run-detail-8765-requests.png` | PASS |
| AC-03 | 现有结果／验收／诊断组件 | `TaskDetailPage.tsx` | 现有回归 + 新页签测试 | `spec71-1280-quality.png`、`spec71-1280-diagnosis.png` | PASS |
| AC-04 | 设计文档构建来源一行 | `TaskDetailPage.tsx`、测试 | 诊断子页签测试 | `spec71-390-detail-2.png` | PASS |
| AC-05 | 设计文档提示优先级 | `TaskDetailPage.tsx`、测试 | 清理标记测试 | 组件测试输出 | PASS |
| AC-06 | 响应式与可访问性基线 | 前端页面 | 浏览器量测、键盘、控制台 | `spec71-390-detail-2.png`、量测记录 | PASS |
| AC-07 | 仓库门禁 | 全部改动 | 前端与文档命令 | 命令输出 | PASS |
| AC-08 | 用户反馈的运行详情跳转问题 | `TaskDetailPage.tsx` | 组件测试 + 8765 走查 | `rule-drawer-in-place-1280.png`、`rule-drawer-in-place-stale-1280.png`、`rule-drawer-in-place-390.png` | PASS |

## 停止条件

- 需要改后端、任务状态机、计数、导出或构建契约：停下报告。
- 需要改任务详情、构建详情或工作台：停下，另立切片。
- 需要修改共享文件：停下报告，由协调者更新。
- 同一失败重复两次、出现并行改动冲突或范围扩大：停下报告。

## 变更记录

- 2026-11-30：创建；用户确认按“运行详情先行”推进，范围限定运行详情 IA 重组。
- 2026-11-30：实现和自动验证完成；前端 353 项、lint／typecheck／format／build 通过；8765 只读走查 `web-882df4d8a213`，1280／390、深链接和控制台通过。同日移除任务详情与规则抽屉的 Agent 活动摘要，构建详情完整时间线保留。spec 状态 `implemented`，等待用户界面验收；证据在仓库外 `workbench/spec-71-run-detail-20261130/`。
- 2026-11-30：修复运行详情规则版本入口。页头「规则版本」和旧规则提示「查看规则版本」改为在当前运行页内打开规则与修复抽屉，关闭后回到原运行，不再跳转工作台。

## 本地验收复核

2026-12-21，基线 `2000207`。正式开发入口 8765 用现有运行 `web-78d8e8aa7d71` 核对静态产物、详情、验收和页内规则抽屉。隔离服务复跑 1280／390，验证运行分析顶级页签、分析／请求日志／技术明细深链接、桌面键盘导航、失败工作项链接和旧规则提示的页内抽屉。运行分析的层级按设计正文 2026-12-09 的验收决定对齐。页面无横向溢出，控制台无错误。

浏览器截图与复跑日志见仓库外 `workbench/spec-workbench-acceptance-20261221/`。
