---
title: 结果有效性与默认导出白名单
spec_id: SPEC-65E
document_type: spec
status: archived
owner: OpenCode
updated: 2026-12-21
design_doc: ../55-数据清理与规则变更设计.md
---

# SPEC-65E 结果有效性与默认导出白名单

> 2026-12-21 归档。批次核心由 `1078c71` 移除。现行 OpenAPI 无 `/api/batches/*` 或批次导出入口，原批次 ZIP 和 manifest 验收保留为历史。单次运行和任务导出入口仍存在，任务默认下载口径按 [SPEC-178](SPEC-178.md)。

## 用户结果

任务列表和任务详情可以读到统一的 `result_validity`，不再只靠页面自行比较版本。批次默认聚合导出只包含与站点当前生效规则一致的 `CURRENT` 结果；旧规则、部分完成、取消、失败、已清理和无法判断的结果不会静默混入当前交付。

单独下载一次历史运行仍然允许，但 ZIP 内新增 `export.json`，写明规则版本、有效性和“仅用于历史对照”的警告，便于人工判断。

## 非目标

- 不改变任务状态机、计数口径、`task-result.json` 内容和结果文件本身。
- 不删除旧运行、旧规则或旧结果。
- 不自动重跑、自动激活、自动清理或自动修改批次交付指针。
- 不实现市场／币种变更、保留策略和异步回收。
- 不改变单个任务导出的现有入口和 allowlist；只增加导出说明文件。

## 结果有效性

`result_validity` 是读模型，不写回任务状态：

| 值 | 判定 | 默认进入批次导出 |
| --- | --- | --- |
| `PENDING` | 任务未到 `FINISHED`／`CANCELLED` | 否 |
| `CURRENT` | 完成，且规则版本和哈希与站点当前生效版本一致 | 是 |
| `STALE_RULE` | 完成，但站点已激活其它规则或哈希不一致 | 否 |
| `PARTIAL` | 完成但结论为 `PARTIAL` | 仅 `partial=true` |
| `CANCELLED` | 任务或结论为取消 | 仅 `partial=true` |
| `FAILED` | 结论为 `FAILED` | 否 |
| `PURGED` | 结果文件已清理 | 否 |
| `UNKNOWN` | 缺少站点指针、规则版本或哈希，无法判断 | 否 |

`archived_at` 只是列表可见性，不改变有效性。返回同时包含 `result_validity_reason` 和 `result_exportable`；`result_exportable` 只表示是否进入默认批次导出，不表示任务能否单独下载。

## 导出规则

- 批次默认导出：只写入 `CURRENT` 的文件；`STALE_RULE`、`FAILED`、`PURGED`、`UNKNOWN` 永远不写入，即使 `partial=true`。
- `partial=true`：额外允许 `PARTIAL` 和 `CANCELLED` 的已有文件，用于显式部分结果导出；仍不包含旧规则结果。
- `batch.json` 的每个站点增加 `result_validity`、`result_validity_reason`、`result_exportable`；`sites.csv` 增加 `result_validity` 列。
- `export_status` 对旧规则、已清理和无法判断分别使用 `stale_rule`、`purged`、`unknown`，不再笼统写成 `missing`。
- 批次汇总计数只统计实际写入结果的站点，不把被白名单排除的结果算进当前交付。
- 单任务导出：终态任务仍可显式下载；ZIP 增加 `export.json`，包含任务、规则、有效性、原因和警告；数据文件 allowlist 不变。

## 已确认与假设

- 结果有效性只读，不改变任务状态、计数、CSV 或 `task-result.json`。
- 旧规则结果仍是历史证据，可通过单任务导出和批次 manifest 查看。
- 没有规则哈希时不做“按版本猜 CURRENT”；返回 `UNKNOWN`，避免把无法核对的结果当成当前交付。
- 批次交付指针 `delivery_task_id` 不被本切片修改；白名单只决定默认 ZIP 是否包含文件。
- 任务导出始终是显式动作，不受批次白名单阻断。

## 约束与 Oracle

- 不修改结果文件、任务账本状态、规则指针和批次交付指针。
- 不把 `archived_at` 当作有效性；归档任务仍按规则比较。
- 不把 `PARTIAL` 或 `CANCELLED` 静默当作 `CURRENT`。
- 不把旧的 `missing` 状态继续用于可解释的旧规则／已清理结果。
- Oracle 是任务读模型、批次 manifest、ZIP 文件列表、CSV 列和回归测试，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 任务读模型返回 `result_validity`、`result_validity_reason`、`result_exportable`；`PENDING`、`CURRENT`、`STALE_RULE`、`PARTIAL`、`CANCELLED`、`FAILED`、`PURGED`、`UNKNOWN` 有直接回归。 |
| AC-02 | MUST | 默认批次导出只写入 `CURRENT`；旧规则结果不写入，即使 `partial=true`；manifest 标为 `stale_rule` 且 `result_exportable=false`。 |
| AC-03 | MUST | `partial=true` 只额外写入 `PARTIAL` 和 `CANCELLED` 的已有文件；默认导出不写入它们。 |
| AC-04 | MUST | `batch.json` 和 `sites.csv` 包含有效性字段；批次汇总只统计实际写入结果的站点。 |
| AC-05 | MUST | 单任务导出继续可用，ZIP 增加 `export.json`，非 `CURRENT` 结果带历史对照警告；原有数据文件 allowlist 不变。 |
| AC-06 | MUST | 受影响测试分组、`ruff`、文档链接和导出通过；OpenAPI 快照如无响应模型变化则保持不变。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 结果有效性读模型 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_web.py` | 任务状态机、结果文件 | — | 8 种有效性及原因通过 | `test_web` | 测试 | IMPLEMENTED |
| T-02 批次导出白名单 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_batches.py` | 交付指针、任务账本 | T-01 | 默认只含 CURRENT；partial 只加 PARTIAL／CANCELLED；stale 永不写入 | `test_batches` | 测试 | IMPLEMENTED |
| T-03 单任务导出说明 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_web.py` | 数据文件 allowlist | T-01 | `export.json` 含规则、有效性和警告 | `test_web` | 测试 | IMPLEMENTED |
| T-04 类型与文档同步 | OpenCode | `app/frontend/src/lib/api.ts`、`docs/55`、`docs/specs/README.md`、`docs/15-交接.md` | 其他设计正文 | T-01～T-03 | 字段、边界和实现状态一致 | 文档链接与导出 | `workbench/spec-65e-result-validity-20261129/` | IMPLEMENTED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；本 spec 完成后由负责人回报状态、测试计数和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 有效性读模型 | `web/app.py` | `test_result_validity_read_model` | 测试 | PASS |
| AC-02 | 默认批次白名单 | `web/app.py` | `test_export_manifest_and_site_files` | 测试 | PASS |
| AC-03 | partial 显式部分导出 | `web/app.py` | 同一测试的 PARTIAL 分支 | 测试 | PASS |
| AC-04 | manifest 与 CSV 字段 | `web/app.py` | 同一测试断言 | 测试 | PASS |
| AC-05 | 单任务导出说明 | `web/app.py` | `test_export_zip_uses_allowlist` | 测试 | PASS |
| AC-06 | 仓库质量门禁 | 全部改动 | API 分组 183 项、`ruff`、前端 303 项、lint／typecheck／format／build、文档检查 | 测试和文档检查 | PASS |

## 实现与验证

2026-11-29 完成：

- `_result_validity` 计算 8 种有效性；`_summary` 返回 `result_validity`、`result_validity_reason`、`result_exportable`。
- 批次导出默认只写入 `CURRENT`；`partial=true` 额外允许 `PARTIAL`／`CANCELLED`；`STALE_RULE`、`PURGED`、`UNKNOWN` 始终不写入。
- `batch.json` 和 `sites.csv` 增加有效性字段；批次汇总只统计实际写入的文件。
- 单任务导出增加 `export.json`，非 `CURRENT` 带历史对照警告；原有 allowlist 不变。
- 前端类型同步可选字段，不改界面。
- 定向测试覆盖有效性矩阵、旧规则排除、partial 显式导出、manifest 和单任务说明；完整 API 分组 183 项、`ruff`、前端 303 项与 lint／typecheck／format／build 通过，文档链接 126 个文件、1740 条链接和导出 ZIP 复核通过。
- spec 状态为 `implemented`，待用户验收后改为 `verified`。

## 停止条件

- 需要修改任务状态、计数口径、结果文件或批次交付指针：停止报告。
- 需要静默删除旧结果或自动重跑：停止报告。
- 需要在本切片处理市场／币种变更和保留策略：拆到独立切片。
- 同一失败重复两次、并行改动冲突或测试数据被污染：停止报告。

## 变更记录

- 2026-11-29：创建并实现第一切片。默认批次导出按 `CURRENT` 白名单；旧规则和无法判断的结果显式标注并排除；单任务导出增加 `export.json`。
