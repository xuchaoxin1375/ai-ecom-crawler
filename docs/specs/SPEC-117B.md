---
title: 任务数据归属与当前数据集
spec_id: SPEC-117B
document_type: spec
status: implemented
owner: OpenCode
design: ../117-任务即规则与任务数据简化设计.md
updated: 2026-12-05
---

# SPEC-117B：任务数据归属与当前数据集

> **状态（2026-12-05）**：已实现，待项目方验收。本切片把采集数据在用户层挂到任务节点：任务当前数据取当前规则下最近一次完整正式运行（`COMPLETED` 或 `PARTIAL`）；试采、定向补采和单商品样本作为辅助数据，不自动替换。运行原始 CSV、日志和快照继续按运行保存，不物理合并成任务级累积表。

## 目标

- 任务详情和任务树能直接看到“当前数据量”和“数据有效性”，不需要先选运行。
- 任务当前数据只来自当前规则下最近一次完整正式运行；定向补采不会覆盖完整数据。
- 规则更新后旧数据标记 `STALE_RULE`，默认导出受限，历史导出仍可显式使用。
- 支持任务级逻辑清空数据；默认不删除运行记录、旧 CSV 或审计。
- 为后续“按商品合并的累积数据集”留出 `run_scope` 和 provenance 边界，但本切片不实现物理合并。

## 非目标

- 不物理合并多次运行的结果，不新增任务级商品表。
- 不迁移或重写历史运行、历史 CSV、历史构建和规则版本。
- 不改变任务规则用户层（属于 [SPEC-117A](SPEC-117A.md)）。
- 不改变运行状态机、采集执行器、worker 调度、规则 schema 和构建验证。
- 不自动把定向补采合并进当前数据；合并留到后续切片。
- 不删除运行记录；需要释放磁盘时沿用现有运行清理套餐。
- 不实现任务级数据目录的新文件布局；打开目录复用现有运行目录接口。

## 已确认决策

| 决策 | 采用方案 | 不采用 |
| --- | --- | --- |
| 任务数据口径 | 当前规则下最近一次完整正式运行 | 最新一次生产运行直接覆盖；或物理合并 |
| 试采 | 作为辅助数据展示，不自动成为当前数据 | 试采直接覆盖正式数据 |
| 定向补采 | `run_scope=targeted`，作为补充数据；不自动覆盖 | 当成普通生产运行直接替换任务数据 |
| 单商品样本 | `run_scope=sample`，只作样本 | 计入任务当前数据 |
| 旧规则数据 | 保留并标记 `STALE_RULE`，默认导出受限 | 自动删除；或继续冒充当前数据 |
| 清空数据 | 任务级逻辑清空；物理清理走现有运行清理 | 清空即静默删除所有运行和文件 |

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 运行范围与数据读模型 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/src/ecom_crawler/runtime/store.py`、`app/src/ecom_crawler/runtime/models.py`、`app/tests/test_workbench.py`、`app/tests/test_api.py`（按实际用例如需） | 运行状态机、采集执行器、CSV 文件布局 | 现有运行映射、`current_result_run` 读模型、任务计数 | 运行读模型带 `run_scope`；任务详情带 `data` 摘要；任务树带 `data_count`／`data_validity`；旧运行按字段推导，不重写 |
| T-02 任务数据清空 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/src/ecom_crawler/runtime/store.py`、`app/src/ecom_crawler/runtime/cleanup.py`（仅复用）、对应测试 | 现有运行清理语义、回收站、物理删除规则 | T-01 | `POST /api/workbench/tasks/{node_id}/data/clear` 设置 `dataset_reset_at`、写审计、幂等；默认不删文件；旧运行仍可查看 |
| T-03 前端任务数据区 | OpenCode | `app/frontend/src/features/workbench/WorkbenchTaskDetailPage.tsx`、`app/frontend/src/features/workbench/WorkbenchTaskDetailPage.test.tsx`、`app/frontend/src/features/workbench/WorkbenchPage.tsx`、`WorkbenchContextMenu.tsx`、`app/frontend/src/lib/api.ts`、对应测试 | 规则抽屉和版本主路径（属于 117A）、CSV 读取逻辑 | T-01、T-02 | 任务详情新增“数据”视图；当前数据、辅助数据、导出、清空和旧数据提示可用；任务树显示数据量和数据状态 |
| T-04 验证与文档 | OpenCode | 本 spec、设计文档、`docs/specs/README.md`、`docs/README.md`、`docs/15-交接.md` | 历史验收、真实采集数据 | T-01～T-03 | 后端相关分组、`ruff`、前端测试、lint、typecheck、format、build、文档检查和 8765 走查通过 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）由协调者更新。本切片不创建真实采集、不调用模型、不写业务数据。

## 数据口径

### 运行范围

新增读模型字段 `run_scope`；新运行写入 `input.run_scope`，旧运行按现有字段推导：

| `run_scope` | 推导条件 | 用途 |
| --- | --- | --- |
| `full` | 没有 `sample_url`，没有 `seed_urls`，且 `discover` 不为 `false` | 完整运行；其中正式完整运行可成为任务当前数据 |
| `targeted` | 有 `seed_urls`，或 `discover=false` | 定向补采；辅助数据 |
| `sample` | 有 `sample_url` | 单商品样本；只作验证 |

`collection_mode` 继续区分试采／正式：`sample` 是试采，`formal` 是正式采集。`run_kind` 继续表示生产／复跑／样本原因，不替代 `run_scope`。

### 当前数据选择

任务当前数据按以下顺序选择：

- 优先找当前规则下的完整正式运行：`run_scope=full`、`collection_mode=formal`、`state=FINISHED`、`outcome=COMPLETED` 或 `PARTIAL`、`plan_id=definition.rule_id`、`plan_version=definition.rule_version`，且 `rule_sha256` 与当前规则版本哈希一致，运行时间晚于 `dataset_reset_at`。
- 没有当前规则的完整正式运行时，回退到最近一次旧规则的完整正式运行，标记 `STALE_RULE`。
- 没有完整正式运行时，回退到最近一次完整试采／定向补采／样本的摘要，标记 `PARTIAL` 或 `EMPTY`；这些数据不作为任务当前数据。
- 所有选择按运行完成时间倒序，取最近一条；不把多条运行合并。

### 数据有效性

| 状态 | 判定 | 当前数据 | 默认导出 |
| --- | --- | --- | --- |
| `CURRENT` | 当前规则下存在 `COMPLETED` 完整正式运行 | 有 | 允许 |
| `STALE_RULE` | 只有旧规则的完整正式运行 | 有，标记旧规则 | 默认不允许；显式历史导出 |
| `PARTIAL` | 当前规则下最近一次完整正式运行已结束但结果为 `PARTIAL`；或只有取消／失败结果 | `PARTIAL` 有当前数据时按部分结果导出；取消／失败无 | 显示部分数据警告；取消／失败不导出 |
| `EMPTY` | 没有任何可用完整运行 | 无 | 不允许 |

### 任务数据清空

- `workbench_task_defs` 新增可空 `dataset_reset_at`。
- `POST /api/workbench/tasks/{node_id}/data/clear` 设置 `dataset_reset_at=now`，复用 `data_cleanups` 写一条任务数据清空审计（`target_type=workbench_task_data`、`level=logical_reset`）；默认不删除运行记录或结果文件。
- 清空后当前数据选择只考虑该时间之后的运行；旧运行仍在运行历史中可查看、可单独导出。
- 释放磁盘继续用现有运行清理；页面提供入口和说明，不把“清空任务数据”做成静默物理删除。
- 同一 `request_id` 重放返回同一结果；清空空任务也返回成功和空摘要。

## 接口与读模型

### 任务详情 `data` 摘要

`GET /api/workbench/tasks/{node_id}` 增加：

```json
{
  "data": {
    "validity": "CURRENT",
    "current": {
      "task_id": "web-...",
      "finished_at": "2026-12-05T...",
      "rule_version": "2026.12.05-2",
      "counts": {"valid_products": 6518, "failed_products": 12}
    },
    "export_run_id": "web-...",
    "reset_at": null,
    "auxiliary": {
      "trial": {"task_id": "web-...", "valid_products": 100, "finished_at": "..."},
      "targeted": {"task_id": "web-...", "valid_products": 7, "finished_at": "..."},
      "sample": {"task_id": "web-...", "finished_at": "..."}
    }
  }
}
```

- `current` 只在 `CURRENT`／`STALE_RULE` 时有值；`PARTIAL`／`EMPTY` 时为 `null`，最近运行放在 `latest_run` 或辅助摘要。
- `export_run_id` 指向当前数据来源运行；`STALE_RULE` 时前端默认禁用，历史导出需显式确认。
- `auxiliary` 只返回摘要，不返回完整 CSV；数据区按需调用现有 `GET /api/tasks/{task_id}/csv`。
- 任务树 `GET /api/workbench/tree` 的任务节点增加 `data_count`、`data_validity`，数据量取当前数据的 `valid_products`，不逐行读 CSV。

### 运行读模型

`_workbench_task_run_payload` 增加 `run_scope`；旧运行按字段推导：

- `sample_url` 存在 → `sample`。
- `seed_urls` 非空或 `discover=false` → `targeted`。
- 其他 → `full`。

### 清空接口

```json
POST /api/workbench/tasks/{node_id}/data/clear
{
  "request_id": "task-data-clear-...",
  "reason": "规则更新后清空旧数据"
}
```

返回清空时间、之前的当前数据摘要和审计编号；不返回已删除文件（默认没有物理删除）。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 任务当前数据只取当前规则下最近一次完整正式运行（`COMPLETED` 或 `PARTIAL`）；试采、定向补采和单商品样本不自动替换。 |
| AC-02 | MUST | 运行读模型带 `run_scope`；旧运行按 `sample_url`／`seed_urls`／`discover` 推导，不重写历史。 |
| AC-03 | MUST | 规则更新后旧规则完整数据仍可查看但标记 `STALE_RULE`；`PARTIAL` 结果仍作为当前数据展示并按部分结果导出；默认导出受限，显式历史导出可用。 |
| AC-04 | MUST | 任务详情有数据视图，显示当前数据来源、计数、有效性、辅助数据和导出入口；任务树任务行显示数据量和数据状态。 |
| AC-05 | MUST | `POST /data/clear` 设置 `dataset_reset_at`、写审计、幂等；默认不删除运行记录或结果文件；清空后当前数据为 `EMPTY`。 |
| AC-06 | MUST | 旧任务、旧运行、旧 CSV、旧规则版本和旧数据可读；`dataset_reset_at` 为空时行为与现状兼容；不做破坏性迁移。 |
| AC-07 | MUST | 不物理合并多次运行，不新增任务级商品表，不改变运行状态机、采集执行器、规则 schema 或构建验证。 |
| AC-08 | MUST | 后端相关分组和 `ruff`、前端全量测试、lint、typecheck、format:check、build 通过；文档链接、示例、导出与复核通过；8765 走查无控制台项目错误，1280／390 无页面级横向溢出。 |
| AC-09 | MUST | 未调用真实模型、未创建真实采集；真实数据量和完整运行验证按授权单独执行。 |

## 验证

实际执行（2026-12-05）：

- 后端 `api` 264 项、`build` 196 项、`runtime` 131 项通过；`ruff check app` 通过；OpenAPI 快照已重新生成。
- 新增用例覆盖：完整正式运行优先于定向补采和样本、`FINISHED/PARTIAL` 仍作为当前数据、旧规则标记 `STALE_RULE`、任务数据清空幂等、`run_scope` 写入和树数据量。
- 前端 88 个测试文件 549 项通过（`--maxWorkers=2`）；lint、typecheck、format:check、build 通过。
- 8765 已重启并加载新构建。任务 `n-ff444e03c9a6` 任务树显示“数据 6,518 / 旧规则数据”；数据页显示来源运行 `web-5cc7728f2978`、6,518 有效／77 失败、规则 `2026.12.05-2`、CSV 预览 6,518 行、辅助区显示定向补采 `web-96f75d08061a` 7 条；按钮“导出旧规则数据”和“清空任务数据…”可见。
- 清空确认弹窗打开后点击“返回”取消，未执行真实清空；清空接口由后端测试覆盖。
- 390×844 下数据页 `scrollWidth=390`，无页面级横向溢出；控制台 0 项目错误；未调用模型、未创建真实采集。

### AC 对应

| AC | 证据 | 状态 |
| --- | --- | --- |
| AC-01～AC-05 | 后端数据选择／清空测试、前端数据页测试、8765 `web-5cc7728f2978` 走查 | PASS |
| AC-06 | 旧规则数据仍显示为 `STALE_RULE`；`dataset_reset_at` 为空时按历史完整运行派生；旧运行未被改写 | PASS |
| AC-07 | 仅新增可空 `dataset_reset_at` 和读模型字段；未物理合并、未改运行状态机、采集执行器或规则 schema | PASS |
| AC-08 | `api` 264、`build` 196、`runtime` 131、前端 549、ruff、lint、typecheck、format、build、OpenAPI 和 8765 走查 | PASS |
| AC-09 | 运行记录和构建记录检查，确认无真实模型／采集调用；清空弹窗未确认 | PASS |

## 风险与回滚

- 旧运行缺少显式 `run_scope` 时靠字段推导，极少数混合输入可能归类不完美；只影响任务当前数据选择，不改变运行本身，出现真实歧义时在 `run_scope` 上补显式记录。
- 规则更新后旧数据仍显示，用户可能误以为是最新规则数据；界面必须同时显示 `STALE_RULE` 和来源规则时间。
- 任务级清空只做逻辑清空，磁盘不会立即释放；用户需要释放空间时要显式使用运行清理，界面要说清楚。
- 任务树数据量依赖运行计数，计数缺失时显示 `—` 或 0，不临时扫描 CSV 造成树刷新变慢。
- 回退：前端恢复按运行查看数据；后端 `data` 字段和 `dataset_reset_at` 可保留不用，不删列；历史运行和数据不变。

## 关联文档

- [任务即规则与任务数据简化设计](../117-任务即规则与任务数据简化设计.md)
- [ADR 0046：任务即规则与任务数据归属](../adr/0046-任务即规则与任务数据归属.md)
- [SPEC-117A：任务规则用户层简化](SPEC-117A.md)
- [任务树、运行归属与试采转正式设计](../92-任务树与运行模式边界设计.md)
- [数据清理、规则变更与结果隔离设计](../55-数据清理与规则变更设计.md)
- [CSV 预览搜索与 URL 采集核查设计](../112-CSV预览搜索与URL采集核查设计.md)
