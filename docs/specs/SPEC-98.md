---
title: Agent 时间线视觉证据与累计耗时
document_type: spec
status: implemented
updated: 2026-12-04
---

# Agent 时间线视觉证据与累计耗时

## 目标

在构建和任务详情的时间线内显示构建视觉证据图片、常驻累计耗时，并提供滚动区右下角的悬浮回到底部按钮；经典版和新版时间线保持一致。

## 非目标

- 不提供任意工作区文件浏览，不读取视觉证据目录以外的文件。
- 不改变规则、验证、采集执行、模型调用或效率报告。
- 不对图片做 OCR、重写或自动视觉评审。
- 不新增前端轮询频率；运行中计时使用本地时钟。

## 任务与边界

| 任务 | 执行者 | 允许修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- |
| T-01 图片清单与接口 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/src/ecom_crawler/web/app.py`、`app/tests/test_builds.py` | 现有 `visual_evidence_status` | `/messages` 返回 `visual_evidence`；图片接口有后缀、大小和路径边界；测试通过 |
| T-02 时间线展示 | OpenCode | `app/frontend/src/lib/api.ts`、`app/frontend/src/features/activity/` 相关组件与测试 | T-01 | 缩略图、弹窗、阻断、空态、累计用时和悬浮按钮可用 |
| T-03 文档与验收 | OpenCode | `docs/98-Agent时间线视觉证据与累计耗时设计.md`、`docs/specs/README.md`、`docs/README.md`、`docs/15-交接.md`、`docs/70-采集Agent活动时间线统一设计.md`、`docs/44-采集视觉证据与待办.md` | T-01、T-02 | 现行文档与测试、8765 走查一致 |

## 验收条件

| 编号 | 级别 | 条件 |
| --- | --- | --- |
| AC-01 | MUST | `/api/builds/{id}/messages` 返回 `visual_evidence`，包含状态、缺失项、阻断原因、图片清单和精简 baseline；旧构建无图片时为空态。 |
| AC-02 | MUST | 汇总图片接口只服务 `out/evidence/visual/` 内的允许后缀图片；工具行图片接口只服务构建工作区内图片；两者都拒绝路径穿越、绝对路径、盘符、非图片后缀和超限文件；返回正确 content type。 |
| AC-03 | MUST | 时间线在 `read`／截图工具动作处内联显示图片，默认展开，点击打开大图弹窗；整次构建的“视觉证据”汇总放在 Agent 对话卡片下方并默认展开，时间线滚动区内不再放汇总块；无图片且无阻断时不渲染汇总块；有阻断时显示原因。 |
| AC-04 | MUST | 经典版和新版时间线头部显示累计用时；运行中每秒更新，结束后冻结，排队时不显示；不新增 API 轮询。 |
| AC-05 | MUST | 离开底部时显示悬浮“回到底部”按钮；点击滚动到底部并恢复跟随；移动端触控目标不小于 40px。 |
| AC-06 | MUST | 不调用模型，不改变 `runtime.llm_calls=0`；后端 build／api 测试、前端测试、lint、typecheck、format、build 和文档检查通过。 |
| AC-07 | MUST | 对话面板使用可见视口高度（新版 `calc(100dvh - 2rem)`、经典版滚动区 `calc(100dvh - 14rem)`），不再用 82vh／900px 上限或 320px 内层高度；1280／390 下阅读区明显高于半屏。 |

## 验证

- `python -m uv run --project app --extra dev --frozen ruff check app`：通过。
- `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q`：150 项通过。
- `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q`：226 项通过；OpenAPI 快照已重生成。
- 2026-12-04 位置调整：视觉证据汇总移到 Agent 对话卡片下方，时间线内移除汇总块；`BuildDetailPage` 新增“visual evidence below the agent conversation”回归。前端 503 项、lint／typecheck／format／build 通过。项目方 2026-12-04 确认“下方 + 默认展开”位置通过；本切片其余 AC 沿用原证据。
- 前端：78 个测试文件、471 项通过；lint、typecheck、format:check、build 通过。
- 8765 用 `build-6da867b17452` 走查：`visual_evidence.status=complete`，商品图 43,465 字节、商品页截图 105,538 字节；汇总和工具行图片接口 200；商品页截图 1704×903，商品图 642×642；成功截图命令行和两次 `read` 图片行动作内联显示图片（默认展开），末尾汇总仍完整；新版和经典版均显示累计用时；对话面板 1280 为 868px（日志 606px）、390 为 812px（日志 430px）；滚动离开底部出现悬浮按钮，点击后 `scrollTop=9513` 并隐藏；1280／390 无页面级横向滚动。
- 证据在仓库外 `workbench/timeline-visual-20261204/`（新版／经典版／390 截图、悬浮按钮、图片弹窗和 messages 响应）。
- `python scripts/check_docs_links.py --require-tracked`、`check_examples.py`、`export_docs.py` 及导出复核：通过。

## 风险与回滚

- 视觉证据目录可能很大：清单最多 20 张、单张 15 MB，只扫描允许后缀，不递归跟随符号链接。
- 图片接口是构建作用域的只读路径：所有相对路径解析后必须仍在视觉证据目录内；失败统一 404。
- 计时可能和服务器 `elapsed_seconds` 有秒级差异：运行中按 `started_at` 本地累计，结束时以服务器字段为准。
- 回滚：删除 `visual_evidence` 字段、图片接口、图片组件、计时 hook 和悬浮按钮；不迁移账本，不删除图片。
