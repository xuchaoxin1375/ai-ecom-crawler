---
title: 品牌值质量检查
spec_id: SPEC-BRAND-QUALITY
document_type: spec
status: verified
owner: OpenCode
updated: 2026-12-21
design_doc: ../02-数据标准与导出.md
---

# SPEC-BRAND-QUALITY 品牌值质量检查

## 用户结果

任务结果中的 `brand` 如果明显是库存、配送或时效文案，例如 `X Display 3 Weeks`，用户能在质量视图中看到明确的字段问题提示；系统保留原值和来源，不静默猜测成另一个品牌。正常品牌值不产生额外异常，任务计数、有效商品和 CSV 列不变。

## 非目标

- 不改写或清空 `brand`，不从商品名、域名、店铺名或标题猜品牌。
- 不改规则、不重新构建、不激活候选，也不自动发起复跑。
- 不新增数据库表或迁移，不改变 `valid_products`、`failed_products`、`outcome` 或九列 CSV。
- 不做品牌百科校验、跨站点品牌库、人工审核工作流或前端批量筛选。
- 不修改请求日志切片 `SPEC-64` 的文件和共享文档。

## 约束与 Oracle

- 字段口径以[数据标准与导出](../02-数据标准与导出.md)和[任务状态与计数契约](../09-任务状态与计数契约.md)为准；采集模板见 [通用采集模板](../18-通用采集模板.md)。
- 质量异常仍按 `source_url` 唯一；新增可选 `field_issues` 对象，当前只支持 `brand`，值域为 `looks_like_availability_text`。
- 判定是保守启发式：库存词（`in stock`、`out of stock`、`pre-order`、`sold out`、`ex display`）或“库存／配送／展示词 + 数字时间单位”的组合；正常品牌如 `Connubia` 不命中。
- 质量异常只提示，不改变商品是否有效；品牌问题与描述不完整、非可选字段缺失可以同时出现。
- Oracle 是任务结果 JSON、`validate_task_result`／`validate_run`、前端质量视图和现有回归测试，不是实现者自述。
- 遇到品牌误判需要改规则、扩展品牌库或引入人工审核时，停止并另立 spec。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | Given 有效商品的 `brand="X Display 3 Weeks"`，When 任务导出，Then `quality_exceptions` 含该 `source_url`，`field_issues.brand="looks_like_availability_text"`，`valid_products` 仍为 1，CSV 的 `brand` 保留原值。 |
| AC-02 | MUST | Given `brand="Connubia"` 或空品牌，When 任务导出，Then 不因品牌产生新的 `quality_exceptions`；空品牌仍按可空字段处理。 |
| AC-03 | MUST | Given 含 `field_issues` 的任务结果和 `records.jsonl`，When `validate_task_result`／`validate_run`，Then 无错误；异常 URL 与记录中的字段问题一致，不能出现结果有异常而记录没有，或反之。 |
| AC-04 | MUST | 任务详情「质量与验收」把 `field_issues` 显示为「字段问题：品牌：疑似库存、配送或时效文案」；质量异常计数包含该条；1280／390 无页面级横向溢出。 |
| AC-05 | MUST | 后端 `model.py`、`validate.py`、`runtime/runner.py` 与前端质量展示使用同一字段名和值域；文档 `02`、`09`、`18` 写明“保留原值、不猜品牌”。 |
| AC-06 | MUST | 后端 `ruff` 和相关测试通过；前端 lint、typecheck、test、format、build 通过；不新增数据库表或迁移，不改变任务计数和 CSV 列。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 后端质量字段 | OpenCode | `app/src/ecom_crawler/model.py`、`app/src/ecom_crawler/validate.py`、`app/src/ecom_crawler/runtime/runner.py`、`app/tests/test_validate.py`、`app/tests/test_execution.py` | 规则文件、任务状态机、`web/app.py`、请求日志切片 | 无 | AC-01～03、05 通过 | `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py all --jobs 1 -k brand -q`、`ruff check app` | 仓库外 `workbench/brand-quality-20261129/` | VERIFIED |
| T-02 前端质量展示 | OpenCode | `app/frontend/src/features/sites/site.ts`、`site.test.ts`、`app/frontend/src/features/tasks/QualityExceptionsSection.tsx` | 任务详情结构、共享表格组件、请求日志切片 | T-01 | AC-04、05 通过 | `npm run lint`、`npm run typecheck`、`npm test`、`npm run format:check`、`npm run build` | 同上 | VERIFIED |
| T-03 文档与探测输出 | OpenCode | `docs/02-数据标准与导出.md`、`docs/09-任务状态与计数契约.md`、`docs/18-通用采集模板.md`、`scripts/live_probe.py`、`app/tests/test_live_probe.py` | 共享文档、其他设计文档 | T-01 | 字段名、值域和“不猜品牌”口径一致；探测摘要能显示字段问题样例 | 文档检查、`python -m unittest` 定向测试 | 同上 | VERIFIED |
| T-04 真实入口验证 | OpenCode | 仅证据目录 | 业务代码 | T-01、T-02 | 8765 加载新构建；用小范围真实运行或现有结果走查质量视图，1280／390 无页面级横向溢出、控制台 0 错误 | 浏览器走查 + `scripts/live_probe.py` | 同上 | VERIFIED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；本 spec 完成后由负责人回报状态、测试计数、8765 入口和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | `02` 品牌口径；`09` 质量异常结构 | `model.py`、`runtime/runner.py` | T-01 回归 | 定向 7 项通过 | PASS |
| AC-02 | `02` 可空字段；`18` 不猜品牌 | `model.py`、`runtime/runner.py` | T-01 回归 | 定向 7 项通过 | PASS |
| AC-03 | `09` 导出与记录一致性 | `validate.py`、`to_record` | T-01 回归 | 定向 7 项通过 | PASS |
| AC-04 | 任务详情质量视图 | `site.ts`、`QualityExceptionsSection.tsx` | T-02 测试、实际入口和隔离账本 | 组件测试、8765 入口、1280／390 品牌正例均通过 | PASS |
| AC-05 | 跨层字段契约 | 后端、前端、文档 | 对照检查 | 字段名与值域一致 | PASS |
| AC-06 | 质量门禁 | 测试与 lint | T-01／T-02 | 后端定向 7 项、`ruff`、前端全量 288 项、lint／typecheck／format／build 通过 | PASS |

## 停止条件

- 启发式在正常品牌上产生明显误报：停止并收敛模式或改为规则级配置，不把猜测写进数据。
- 需要改规则、重新构建或激活候选：另立规则修复 spec，并按真实模型预算申请授权。
- 需要改任务状态、计数、数据库或 CSV 列：停下并更新设计／ADR。
- 同一失败重复两次、范围超出允许路径、发现并行 agent 改动：停下报告，不覆盖。

## 变更记录

- 2026-11-29：创建草稿，待协调者确认 AC、修改边界和负责人后转 `approved`。本地已有未提交原型，批准后按本 spec 复核并补证据。
- 2026-11-29：项目方要求一并提交；本地原型标记 `implemented`，后端定向与前端全量自动验证通过。AC-04 的真实 8765 质量视图走查待补，共享文件由协调者更新。

## 本地验收复核

2026-12-21，基线 `2000207`。在回环商品夹具走真实采集、导出与 `validate_run`，质量异常含 `looks_like_availability_text`，有效数为 1，CSV 仍为九列且品牌保留 `X Display 3 Weeks`。1280／390 隔离服务显示来源和品牌字段问题，异常数为 1。8765 既有运行的验收页也通过走查，实际三条质量异常中没有品牌类，品牌正例来自隔离账本。无页面级横向溢出和控制台错误。

浏览器截图与复跑日志见仓库外 `workbench/spec-workbench-acceptance-20261221/`。
