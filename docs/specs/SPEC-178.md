---
title: 任务默认导出遵守当前数据契约
spec_id: SPEC-178
document_type: spec
status: approved
owner: OpenCode
design: ../117-任务即规则与任务数据简化设计.md
updated: 2026-12-21
---

# SPEC-178 任务默认导出遵守当前数据契约

任务当前数据契约已在 [SPEC-117B](SPEC-117B.md) 落地：任务当前数据只取当前规则下最近一次完整正式运行，`CURRENT` 可默认导出，`PARTIAL` 有当前数据时按部分结果导出，`STALE_RULE` 需要显式历史导出，`EMPTY`、试采、定向补采、样本、取消／失败运行不能冒充默认导出。任务详情的数据页签已按该契约调用显式运行导出，但任务默认导出接口 `GET /api/workbench/tasks/{node_id}/export` 仍走另一套“最近终态生产运行”选择，导致树菜单与页头默认导出可能返回旧规则、定向补采或已取消的最近运行，甚至在只有试采运行时仍可能导出。

本切片只统一任务默认导出的运行选择、拒绝条件和前端入口提示；不改变当前数据选择规则、运行状态机或单运行导出接口。

## 当前实现与证据

2026-12-21 只读代码核对：

- `app/src/ecom_crawler/web/workbench_views.py` 的 `_task_data_selection` 与 `_task_data_payload` 已实现当前数据契约：校验 `run_scope=full`、`collection_mode=formal`、`state=FINISHED`、`outcome in {COMPLETED, PARTIAL}`、规则版本与哈希匹配当前规则、晚于 `dataset_reset_at`，并输出 `validity`、`export_run_id`、`stale_export_run_id`。
- `app/src/ecom_crawler/web/workbench_api.py` 的 `_workbench_task_export_run` 在未传 `run_id` 时只按 `usable` 过滤样本和状态（`FINISHED`/`CANCELLED`），取最近一条非样本运行；不检查 `run_scope`、`collection_mode`、规则版本／哈希、`dataset_reset_at` 或有效性，也不区分 `STALE_RULE` 与 `CURRENT`。只有样本单测覆盖，试采完整运行、定向补采、旧规则与取消运行均可能被默认导出。
- `app/src/ecom_crawler/web/tasks_api.py` 的 `task_export_response` 对所有 `validity != CURRENT` 的运行写入同一句“仅用于历史对照”警告，当前规则下的 `PARTIAL` 导出也会被写成历史对照。
- 前端 `WorkbenchPage.tsx` 的任务树右键“导出任务结果”、`WorkbenchTaskDetailPage.tsx` 页头按钮只在 `actions.export_run_id`（仅 `CURRENT`）时启用或直接调用默认导出；数据页签已按显式 `run_id` 导出当前／部分／旧规则数据。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 默认导出复用当前数据选择 | OpenCode | PLANNED | `app/src/ecom_crawler/web/workbench_api.py`、`app/src/ecom_crawler/web/workbench_views.py`、`app/tests/test_workbench.py` |
| T2 导出元数据与警告区分当前部分／旧规则 | OpenCode | PLANNED | `app/src/ecom_crawler/web/tasks_api.py`、`app/src/ecom_crawler/web/workbench_api.py`、`app/tests/test_workbench.py`、必要时 `app/tests/test_api.py` |
| T3 前端默认导出入口与数据页签口径一致 | OpenCode | PLANNED | `app/frontend/src/features/workbench/WorkbenchPage.tsx`、`WorkbenchTaskDetailPage.tsx`、`workbenchMenus.tsx`、对应测试与 fixtures、`app/frontend/src/lib/apiTasks.ts` |
| T4 文档与验证记录 | OpenCode | PLANNED | 本页、`docs/117-任务即规则与任务数据简化设计.md`（仅澄清默认导出口径）、`docs/49-任务树与最近任务工作台设计.md`、规格索引与交接 |

实现只复用 `_task_data_selection`／`_task_data_payload` 的判定，不得在导出路由复制第二套筛选条件，也不得回退到 `site_rules` 旧指针。允许修改路径不含运行状态机、CSV 解析、清理套餐与任务数据清空。

## 设计说明与机制图

默认导出（请求不带 `run_id`）改由任务当前数据选择驱动：`CURRENT` 选中当前数据运行；`PARTIAL` 且存在当前规则完整正式运行（`outcome=PARTIAL`）时按部分结果导出；`STALE_RULE` 与 `EMPTY` 以及只有取消／失败／试采／定向／样本／进行中运行的情况一律返回 `409`，错误中给出有效性、可用的 `export_run_id` 或 `stale_export_run_id` 指引，不返回 ZIP。旧规则或辅助数据只能通过显式 `run_id` 导出：路由继续校验运行归属与样本禁止规则，终端历史运行按既有 `partial` 参数规则导出，ZIP 中 `export.json` 标明实际有效性、规则版本、来源运行和警告类型。

`task_export_response` 区分三类说明：`CURRENT` 无警告；当前规则的 `PARTIAL` 写“部分数据”警告；`STALE_RULE` 或旧运行显式导出写“仅用于历史对照，不代表站点当前生效规则下的结果”，并保留规则版本。前端树菜单与页头默认导出只在任务数据存在默认可导出运行（`CURRENT` 或 `PARTIAL` 有当前运行）时启用；`STALE_RULE` 引导到数据页签的显式“导出旧规则数据”，`EMPTY` 不提供默认导出；运行级“导出本次运行”继续走显式运行导出并标注有效性。

```mermaid
flowchart LR
  A["任务默认导出请求<br/>不带 run_id"] --> B["复用任务当前数据选择"]
  B --> C{"数据有效性"}
  C -->|CURRENT| D["导出当前数据运行"]
  C -->|PARTIAL 且有当前运行| E["按部分结果导出"]
  C -->|STALE_RULE / EMPTY| F["409 拒绝默认导出<br/>返回显式导出指引"]
  G["显式 run_id 导出"] --> H["校验归属与样本限制<br/>标注实际有效性后导出"]
```

## 验收条件

- **AC-01 选择逻辑同源（MUST）**：不带 `run_id` 的任务导出与任务详情 `data` 摘要返回同一来源运行与有效性；新增或修改的判定只调用同一选择实现，不复制排序规则；`dataset_reset_at` 之后的限制、规则版本与哈希匹配同样生效。
- **AC-02 默认导出白名单（MUST）**：默认导出在 `CURRENT` 时返回该运行的 ZIP；当前规则完整正式运行 `outcome=PARTIAL` 时按部分结果导出并在元数据标注 `PARTIAL`；`STALE_RULE`、`EMPTY`、只有取消／失败运行、只有试采（`collection_mode=sample` 含无 `sample_url` 的完整试采）、定向补采、样本或进行中运行返回 `409` 且不写文件、不返回 ZIP。最近一条终态运行是旧规则或定向补采时，只要当前规则下有合法完整正式运行，默认仍导出当前数据运行。
- **AC-03 显式导出历史与辅助运行（MUST）**：提供属于该任务的 `run_id` 时可按既有单运行导出规则导出历史运行（含 `STALE_RULE`、定向补采、试采）；样本运行仍返回 `SAMPLE_RUN_NOT_EXPORTABLE`，未结束运行在 `partial` 未确认时保持 `EXPORT_NOT_READY`，不属于该任务或不存在返回 `NOT_FOUND`。旧规则导出的 `export.json` 保留来源运行、规则版本、实际有效性与历史警告。
- **AC-04 导出元数据区分部分与历史（MUST）**：当前规则 `PARTIAL` 的导出不得写成“仅用于历史对照”；其元数据写明部分结果及原因。旧规则／显式历史导出的元数据保持历史对照警告；`CURRENT` 导出不带历史警告。导出 ZIP 既有文件清单与质量状态归一化保持兼容。
- **AC-05 前端入口一致（MUST）**：任务树任务菜单“导出任务结果”与任务详情页头默认导出仅在存在默认可导出当前数据（`CURRENT` 或 `PARTIAL` 有当前运行）时请求默认导出；`STALE_RULE` 与 `EMPTY` 禁用或展示原因并指向数据页签／显式导出，不发起会误判为成功下载的默认请求；数据页签的“导出当前数据”“导出部分数据”“导出旧规则数据”和运行级“导出本次运行”保持显式 `run_id` 语义，`PARTIAL` 按部分结果导出。窄屏布局与控制台无新增错误。
- **AC-06 验证与回归（MUST）**：后端补回归覆盖 `STALE_RULE` 默认拒绝、`EMPTY`、试采完整运行、定向补采晚于当前数据、取消运行、`dataset_reset_at`、显式历史导出与元数据警告，修复前能复现错误选择、修复后通过；既有单运行导出与质量归一化不退化。相关后端分组与 `ruff check app`、前端 `npm run verify`、文档检查与导出复核通过；不调用真实站点或模型。

## 验证方式与证据

- 后端复用 `app/tests/test_workbench.py` 的临时账本、`TestClient` 与已写入的运行输出夹具，构造规则切换、重置时间与多类运行并存场景。
- 前端使用既有 Vitest 页面夹具验证菜单／页头禁用与数据页签显式导出请求，不新增浏览器自动化套件。
- 验证记录写入本页并同步规格索引与交接；回退只需撤回导出选择、元数据与前端入口改动，无数据迁移，历史运行与文件保留。

## 验证记录

待实现后填写。
