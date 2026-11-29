---
title: 请求日志与任务明细收敛
spec_id: SPEC-64
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-29
design_doc: ../64-请求日志与任务明细收敛设计.md
---

# SPEC-64 请求日志与任务明细收敛

## 用户结果

商品任务的任务详情不再同时铺开实时数据和全量任务明细；用户需要排查抓取问题时，可以在独立的「请求日志」Tab 按时间倒序查看每一次抓取尝试，并按错误、重试、429 或 URL／错误摘要定位。失败项入口和网址发现任务的结果列表保持可用。

## 非目标

- 不恢复站点详情路由，不做跨运行、跨站点或跨规则版本的请求对比。
- 不改变 `requests.ndjson` 写入格式、容量上限、商品计数和失败分类口径。
- 不做请求导出、请求详情弹窗、请求头／响应头／响应体和浏览器内部资源请求。
- 不改任务状态机、预算、构建、规则激活或反馈流程。
- 不改共享文件 `docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md`；由协调者统一更新。

## 约束与 Oracle

- 请求遥测字段以[任务运行分析 Tab 设计](../59-任务运行分析Tab设计.md#请求日志)和[请求日志与任务明细收敛设计](../64-请求日志与任务明细收敛设计.md)为准。
- `requests.ndjson` 是只读诊断证据；请求失败与商品失败分开，不用请求日志改写任务计数。
- 旧运行没有 `requests.ndjson` 时显示“无请求记录”，不用 0 冒充；截断和坏行单独提示。
- 失败项入口 `?items=failed` 和发现任务的网址明细是既有用户路径，不能被本次收敛破坏。
- Oracle 是 API 契约、前端可观察状态和现有回归测试，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 商品任务「数据明细」默认只显示实时数据（CSV 预览），不显示全量「任务明细」；`?items=failed` 显示「失败工作项」且链接可返回数据明细；网址发现任务仍显示网址明细。 |
| AC-02 | MUST | 任务详情新增「请求日志」Tab，位于「运行分析」之后；表格按时间倒序显示时间、状态、引擎、URL、尝试、耗时、大小和错误，支持全部／错误／重试／429 筛选、URL 或错误摘要搜索和分页。 |
| AC-03 | MUST | `GET /api/tasks/{task_id}/requests` 支持 `limit`、`offset`、`level`、`q`，返回 `available`、`reason`、`truncated`、`skipped_lines`、`total`、`items`；旧运行返回 `legacy`，未开始任务返回 `not_started`，空文件返回 `empty`；未知任务 404，非法参数 422，ETag 命中 304。 |
| AC-04 | MUST | 运行中每 5 秒刷新，终态停止轮询；切走 Tab 后不继续请求；读取失败保留上一次成功数据并显示区块级错误；筛选无结果有清除入口。 |
| AC-05 | MUST | 1280 和 390 宽度无页面级横向溢出，请求表只在容器内横向滚动；页面控制台 0 错误；当前 8765 用户入口加载新构建。 |
| AC-06 | MUST | 不新增数据库表或迁移，不改变 `requests.ndjson` 写入、清理和商品口径；后端 `ruff`、受影响测试和前端 lint／typecheck／format／test／build 通过。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 请求日志读取与 API | OpenCode | `app/src/ecom_crawler/runtime/request_log.py`、`app/src/ecom_crawler/web/app.py` 的请求日志导入与端点、`app/tests/test_request_log.py`、`app/tests/test_task_requests_api.py`、`app/schemas/openapi.json` | 其他 API、任务状态机、遥测写入 | 无 | 读取、筛选、分页、旧运行、截断和 ETag 回归通过 | `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q` | 仓库外 `workbench/request-log-20261129/` | VERIFIED |
| T-02 任务详情与请求日志 Tab | OpenCode | `app/frontend/src/lib/api.ts`、`app/frontend/src/features/tasks/TaskDetailPage.tsx`、`TaskDetailPage.test.tsx`、`TaskItemsSection.tsx`、`TaskRequestLogSection.tsx`、`TaskRequestLogSection.test.tsx` | 其他前端页面、共享组件行为、请求日志写入 | T-01 | Tab、表格、筛选、搜索、分页、失败项和发现任务回归通过 | `npm run lint`、`npm run typecheck`、`npm test`、`npm run format:check`、`npm run build` | 同上 | VERIFIED |
| T-03 设计文档同步 | OpenCode | `docs/64-请求日志与任务明细收敛设计.md`、`docs/40-任务详情改版设计.md`、`docs/59-任务运行分析Tab设计.md` | `docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` | 无 | 设计、Tab 顺序和后续扩展说明一致 | `python scripts/check_docs_links.py`、`python scripts/export_docs.py` | 同上 | VERIFIED |
| T-04 真实入口验证 | OpenCode | 仅证据目录 | 业务代码 | T-01、T-02 | 8765 走查通过，1280／390 无页面级横向溢出、控制台 0 错误 | 浏览器走查 + `scripts/live_probe.py` | 同上 | VERIFIED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；本 spec 完成后由负责人回报状态、测试计数、8765 入口和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 任务详情设计与用户确认 | `TaskDetailPage.tsx`、`TaskItemsSection.tsx` | 前端定向回归 + 8765 数据／失败视图 | `requests-1280.png`、走查快照 | PASS |
| AC-02 | 设计文档 Tab 与表格契约 | `TaskRequestLogSection.tsx`、`TaskDetailPage.tsx` | 前端定向回归 + 8765 筛选／搜索／分页 | `requests-1280.png`、走查快照 | PASS |
| AC-03 | API 契约与 `request_log.py` | `runtime/request_log.py`、`web/app.py` | 后端定向 14 项 + `api` 分组 168 项 | 测试输出 | PASS |
| AC-04 | 状态矩阵与失败回退 | `TaskRequestLogSection.tsx` | 前端回归 + 旧运行 8765 走查 | 组件测试、`web-a32c3e077315` 快照 | PASS |
| AC-05 | 响应式与真实入口要求 | 前端页面 | 8765 1280／390 量测与截图 | `requests-1280.png`、`requests-1280-bottom.png`、`requests-390-top.png`、`requests-390-rows.png`、`requests-390-bottom.png` | PASS |
| AC-06 | 只读边界与仓库校验 | 全部改动 | 后端全量 675 项、前端 286 项、lint／typecheck／format／build、文档检查 | 命令输出 | PASS |

## 停止条件

- 需要新增数据库表、改变遥测格式或商品口径：停下，更新设计并请用户确认。
- 需要修改共享文件或其他切片路径：停下报告，不覆盖。
- 同一失败重复两次、并行改动冲突或范围扩大：停下报告。
- 真实站点或模型调用不在本 spec 的完成条件内；需要时另立 spec 并申请预算。

## 变更记录

- 2026-11-29：创建。用户确认“单独请求日志 Tab、保留失败项视图”，并选择新建本 spec 继续实现。
- 2026-11-29：实现和自动验证完成；spec 状态 `implemented`，等待用户界面验收。共享文件与验收记录由协调者更新。
- 2026-11-29：用户按分段视口截图验收通过；spec 状态改为 `verified`，共享文件由协调者更新。
