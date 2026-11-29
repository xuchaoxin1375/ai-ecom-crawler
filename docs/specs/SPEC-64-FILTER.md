---
title: 请求日志高级筛选
spec_id: SPEC-64-FILTER
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-29
design_doc: ../64-请求日志与任务明细收敛设计.md
---

# SPEC-64-FILTER 请求日志高级筛选

## 用户结果

用户可以在任务详情的「请求日志」中按 URL、状态、引擎、类型、尝试次数、耗时、大小和错误摘要组合筛选，多条条件用「且／或」连接；错误、重试和 429 仍是可一键增删的常用条件。筛选在服务端执行，总数和分页与筛选结果一致。

## 非目标

- 不做 SQL、查询语言、嵌套括号、正则、多值 `in`、时间范围和跨运行筛选。
- 不改变 `requests.ndjson` 写入格式、容量上限、商品计数或任务状态。
- 不新增数据库表或迁移；不改变请求日志 Tab 的表格列和数据来源。
- 不改共享文件 `docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md`；由协调者更新。

## 约束与 Oracle

- 筛选字段和操作符以[请求日志与任务明细收敛设计](../64-请求日志与任务明细收敛设计.md#高级筛选增强2026-11-29)为准。
- 保留旧 `level`／`q` 参数兼容；新增 `filter` 和 `match`，同时出现时按 AND 组合。
- 条件在服务端校验并在分页前执行；`total`、`offset`、`limit` 和 ETag 都反映当前筛选。
- 字符串比较大小写不敏感；空值按空字符串参与比较；`is_error` 等价于状态 0 或 ≥400。
- Oracle 是 API 契约、前端可观察状态、现有回归和真实入口，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 请求日志支持快捷条件「错误」「重试」「429」和字段／操作符／值构建器；条件以 chips 展示，可逐条删除和全部清除；快捷条件与手工条件使用同一状态。 |
| AC-02 | MUST | 两个及以上条件时提供「且／或」切换；切换后从第一页重新查询，摘要显示匹配总数和条件数；筛选后为空时保留 chips 和清除入口。 |
| AC-03 | MUST | `GET /api/tasks/{task_id}/requests` 接受 `filter` JSON 和 `match=all|any`；支持约定的字段、操作符和值类型；未知字段、非法操作符、缺失或错误值、非法 JSON、超过 12 个条件返回 400 `INVALID_FILTER`；旧 `level`／`q` 仍可用。 |
| AC-04 | MUST | `total`、分页、截断统计和 ETag 按筛选参数计算；筛选变化回到第一页；读取失败显示区块级错误，不清空已有条件。 |
| AC-05 | MUST | 1280 和 390 宽度无页面级横向溢出；chips 和构建器可键盘操作，删除按钮有可访问名称；控制台 0 错误。 |
| AC-06 | MUST | 后端 `ruff`、受影响测试和全量测试通过；前端 lint／typecheck／format／test／build 通过；不新增数据库表或迁移。 |
| AC-07 | MUST | 运行中的任务可在关闭／5／10／30／60 秒之间调整自动刷新；终态停止轮询并禁用选择器；手动刷新始终可用；关闭后摘要明确显示“自动刷新已关闭”。 |
| AC-08 | MUST | 常用条件显示整次运行的计数，例如「错误(0)」「重试(2)」「429(1)」；计数不受当前筛选影响，旧运行或空日志不显示数字；计数由服务端读取日志时统计。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 服务端条件过滤 | OpenCode | `app/src/ecom_crawler/runtime/request_log.py`、`app/src/ecom_crawler/web/app.py` 的请求日志端点、`app/tests/test_request_log.py`、`app/tests/test_task_requests_api.py`、`app/schemas/openapi.json` | 其他 API、遥测写入、任务状态机 | 无 | 条件解析、匹配、且/或、校验、分页和 ETag 通过 | `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q` | 仓库外 `workbench/request-log-filters-20261129/` | VERIFIED |
| T-02 筛选器 UI | OpenCode | `app/frontend/src/lib/api.ts`、`app/frontend/src/features/tasks/TaskRequestLogSection.tsx`、`TaskRequestLogSection.test.tsx` | 任务详情结构、共享表格组件、其他页面 | T-01 | 快捷 chips、计数、刷新频率、构建器、且/或、清除和空态通过 | `npm run lint`、`npm run typecheck`、`npm test`、`npm run format:check`、`npm run build` | 同上 | VERIFIED |
| T-03 设计文档 | OpenCode | `docs/64-请求日志与任务明细收敛设计.md`、本 spec | 共享文档 | 无 | 筛选器结构、字段表、API 和边界与实现一致 | 文档链接和导出检查 | 同上 | VERIFIED |
| T-04 真实入口验证 | OpenCode | 仅证据目录 | 业务代码 | T-01、T-02 | 8765 真实运行添加、组合、删除条件；1280／390 无页面级横向溢出、控制台 0 错误 | 浏览器走查 | 同上 | VERIFIED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；本 spec 完成后由负责人回报状态、测试计数、8765 入口和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 设计文档条件与快捷语义 | `TaskRequestLogSection.tsx` | 前端定向回归 + 8765 快捷 chips | 组件测试、`filters-1280-applied.png` | PASS |
| AC-02 | 设计文档且/或与空态 | `TaskRequestLogSection.tsx` | 前端定向回归 + 8765 且/或 | `filters-1280-logic.png`、`filters-390-controls.png` | PASS |
| AC-03 | 设计文档 API 契约 | `request_log.py`、`web/app.py` | 后端定向 19 项 + 真实 400 | 测试输出、`acceptance.json` | PASS |
| AC-04 | 分页与 ETag 一致性 | `request_log.py`、`TaskRequestLogSection.tsx` | 前后端回归 + 真实筛选 | 测试输出、`acceptance.json` | PASS |
| AC-05 | 响应式与可访问性 | 前端页面 | 8765 1280／390 量测与截图 | `filters-1280-*.png`、`filters-390-*.png` | PASS |
| AC-06 | 质量门禁 | 全部改动 | 后端串行 682 项、前端 288 项、lint／typecheck／format／build | 命令输出 | PASS |
| AC-07 | 运行中可调刷新、终态停止 | `TaskRequestLogSection.tsx` | 前端回归 + 8765 | 组件测试、`filters-1280-applied.png` | PASS |
| AC-08 | 常用条件整次计数 | `request_log.py`、`TaskRequestLogSection.tsx` | 后端与前端回归 + 8765 | 组件测试、`acceptance.json` | PASS |

## 停止条件

- 需要改变遥测格式、商品计数、数据库或跨运行范围：停下并更新设计。
- 需要修改共享文件或其他切片路径：停下报告，不覆盖。
- 同一失败重复两次、并行改动冲突或范围扩大：停下报告。
- 真实站点或模型调用不在本 spec 的完成条件内。

## 变更记录

- 2026-11-29：创建。用户确认“字段+操作符+值构建器”和“快捷条件并入 chips”，字段范围按设计文档实现。
- 2026-11-29：实现和自动验证完成；spec 状态 `implemented`，等待用户界面验收。共享文件与验收记录由协调者更新。
- 2026-11-29：用户验收通过高级筛选、可调刷新频率和常用条件计数；spec 状态改为 `verified`，共享文件由协调者更新。
