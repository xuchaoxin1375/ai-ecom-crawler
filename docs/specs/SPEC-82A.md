---
title: 任务自带规则 P1a：任务独占规则与构建归属
spec_id: SPEC-82A
document_type: spec
status: verified
owner: OpenCode
updated: 2026-12-01
design_doc: ../82-任务自带规则P1a设计.md
---

# SPEC-82A 任务自带规则 P1a：任务独占规则与构建归属

## 目标

把“一个任务就是一个规则”落成新的默认模型：

- 新建任务由服务端分配独立 `rule_id`（`task-<node_id>`），不再选择规则包；同站任务互不关联。
- 任务构建写 `origin_task_id`，构建简报、规则安装路径、验证基线、激活和自动采集都以任务规则为准。
- 新增任务规则读取和激活接口；激活一次完成校验、任务指针更新、版本状态和审计，不再写站点规则指针。
- 任务树、任务详情、规则抽屉和构建详情按任务归属展示。
- 旧站点模型任务和旧规则不迁移；验收后通过重置命令备份并清空旧内容，保留批次、分组和系统设置。

本切片对应 [82](../82-任务自带规则P1a设计.md) 的 P1a；不实现多轮对话、跨任务复制规则、旧模型迁移和批次指针退役。

## 非目标

- 不保留旧站点规则模型的兼容读路径；旧内容由重置命令清空。
- 不实现 79 的对话、回放分支和 turn 表。
- 不实现跨任务共享或复制规则；任务删除后的规则自动清理留到后续切片。
- 不改变批次作为分组、创建和导出容器的定位。
- 不自动激活修复、重做或候选继续修复；只有首次接入构建保持宿主机自动激活。
- 不改变运行状态机、结果有效性白名单和导出格式。

## 验收条件

| 编号 | 场景 | 完成判据 |
| --- | --- | --- |
| AC-01 | 任务即规则 | `POST /api/workbench/tasks` 不再接受规则选择；新任务返回独立 `rule_id=task-<node_id>`，版本和路径为空；同站两个任务 `rule_id` 不同，不再触发同类任务确认 |
| AC-02 | 构建归属 | 任务构建写入 `origin_task_id`；`GET /api/builds?origin_task_id=...` 只返回该任务构建；任务树、任务详情和构建详情只显示该任务构建 |
| AC-03 | 候选隔离 | `GET /api/workbench/tasks/{node_id}/rules` 只返回该任务 `rule_id` 下的版本和候选；任务 A 的候选不出现在任务 B |
| AC-04 | 激活闭环 | `POST /api/workbench/tasks/{node_id}/rule/activate` 校验任务归属、验证门禁、文件哈希和期望指针；事务内更新任务当前规则、目标版本 `active`、原版本 `superseded` 并写 `task_rule_activations`；不写 `site_rules`／`batch_sites` |
| AC-05 | 幂等与冲突 | 同一 `request_id` 重放返回同一激活记录；期望版本或哈希不符返回 409；任务有活跃运行返回 409；激活当前版本不新增记录 |
| AC-06 | 运行快照 | 新运行使用任务当前规则并保存版本、路径、哈希和包哈希；旧运行不受任务换版影响；`result_stale` 按任务当前规则计算 |
| AC-07 | 构建链路 | 待接入任务能生成并安装自己的规则；修复、重做、重写和候选继续修复保持同一任务规则身份并提升版本；首次接入验证通过后自动写任务当前规则；自动采集使用任务规则 |
| AC-08 | 旧数据重置 | 重置命令默认 dry-run 且不修改数据；`--yes` 执行前备份数据库和规则目录，删除任务、运行、构建、反馈、规则版本、站点规则、激活、清理和回收站内容，保留 `app_settings`、批次和分组，清空批次站点的任务／规则／构建／交付指针 |
| AC-09 | 界面 | 新建任务无规则选择；任务树、任务详情、规则抽屉和构建详情按任务规则展示；1280／390 无页面级横向溢出，键盘和 axe 走查通过 |
| AC-10 | 回归与证据 | 后端 `api`／`build` 分组、`ruff`、前端测试、lint、typecheck、format、build、文档检查和 8765 走查通过；不虚构真实模型构建或真实删除证据 |

## 任务与边界

| 任务 | 内容 | 负责人 | 允许修改 |
| --- | --- | --- | --- |
| T-01 | 账本与模型：任务规则身份、`builds.origin_task_id`、`task_rule_activations`、任务规则读写和重置计数 | OpenCode | `app/src/ecom_crawler/runtime/store.py`、`app/src/ecom_crawler/runtime/models.py`、`app/tests/test_store.py`、`app/tests/test_workbench.py` |
| T-02 | 构建管线：任务规则解析、简报、安装目录、验证基线、自动激活、自动采集、修复／重做／重写继承 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/src/ecom_crawler/harness/models.py`、`app/tests/test_builds.py`、`app/tests/test_build_task.py` |
| T-03 | API 与读模型：新建／编辑任务、任务规则接口、激活接口、任务详情／树／启动预览、构建响应和过滤 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_workbench.py`、`app/tests/test_rules.py`（如存在） |
| T-04 | 前端：新建任务对话框、任务树、任务详情、规则抽屉、构建详情和候选卡、API 类型 | OpenCode | `app/frontend/src/features/workbench/WorkbenchTaskDialog.tsx`、`WorkbenchPage.tsx`、`WorkbenchTaskDetailPage.tsx`、`WorkbenchRuleDrawer.tsx`、`app/frontend/src/features/rules/RuleCandidateCard.tsx`、`app/frontend/src/features/builds/BuildDetailPage.tsx`、`app/frontend/src/lib/api.ts` 及对应测试 |
| T-05 | 重置命令：dry-run、备份、删除内容表、保留设置和批次、清空批次站点指针、清空规则目录 | OpenCode | `app/src/ecom_crawler/cli.py`、`app/src/ecom_crawler/runtime/store.py`、`app/tests/test_cli.py` |
| T-06 | 规格索引、交接、设计状态和证据 | OpenCode | 本 spec、`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`docs/82-任务自带规则P1a设计.md` |

共享文件只由协调者更新；本切片不修改批次清理语义、运行状态机和多轮对话设计。

## 实施要点

### 任务规则身份

- 任务节点和定义创建时生成 `node_id` 和 `rule_id=task-<node_id>`。
- 新建任务请求中的 `rule_id`／`rule_version` 不再生效；非空时返回 `INVALID_RULE`，提示新任务从空规则开始。
- 编辑任务不再允许改规则身份或版本；规则变化只走激活接口。
- 同站重复任务检查移除；保留名称和路径校验。

### 构建

- `BuildStartRequest` 增加可空 `origin_task_id`；任务路径必须提供，批次直连路径可空。
- `BuildRecord` 增加 `origin_task_id`，创建、读取、列表和重建继承。
- 任务构建的规则身份固定为任务 `rule_id`；安装路径为 `tasks/<node_id>/...`。
- 验证基线、父版本、回归规则和自动激活都从任务定义解析，不读 `site_rules`。
- 首次接入构建通过后更新任务当前规则；修复／重做保持候选。
- 自动采集使用任务规则；`create_task_for_site` 的接入检查改为任务规则身份。

### 激活

- 新表 `task_rule_activations`，字段：`activation_id`、`request_id`（唯一）、`node_id`、`rule_id`、`action`、`from_version`、`from_sha256`、`to_version`、`to_sha256`、`actor`、`reason`、`created_at`。
- 激活事务：
  - 校验任务、候选、来源构建、验证门禁、文件哈希和期望指针。
  - 目标版本 `active`；同 `rule_id` 下原 `active` 版本改 `superseded`。
  - 更新 `workbench_task_defs.rule_version`／`rule_path`／`updated_at`。
  - 写激活审计。
- 不修改 `site_rules`、`batch_sites` 或 `rule_versions` 之外的站点状态。

### 重置

- 新增 `python -m ecom_crawler reset-content` 命令。
- 默认 dry-run；`--yes` 执行；要求服务停止。
- 备份数据库到 `--backup-dir`（默认数据库同目录 `backups/`）和规则目录 zip。
- 删除内容表；保留 `app_settings`、`batch_folders`、`batches`；重置 `batch_sites` 的 `task_id`、`delivery_task_id`、`rule_id`、`rule_version`、`rule_path`、`build_id`，`readiness` 置为 `needs_onboarding`。
- 清空规则目录内容，保留目录。
- 输出删除计数、保留计数、备份路径和失败项。

## 验证

后端：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q
python -m uv run --project app --extra dev --frozen ruff check app
```

前端：

```powershell
cd app/frontend
npm run lint
npm run typecheck
npm test
npm run format:check
npm run build
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

8765 走查：

- 新建两个同站任务，确认各自 `rule_id` 不同、无同类任务确认。
- 用待接入任务启动接入构建（不调用真实模型时用 fake adapter 或只读夹具），确认构建归属和安装路径。
- 走查任务树、任务详情、规则抽屉、构建详情和候选卡；确认站点规则信息不再出现。
- 确认 1280／390 无页面级横向溢出，控制台无项目错误。
- 旧数据重置只在验收后执行；执行前备份并记录 dry-run 输出。

## 证据要求

- 后端分组通过记录和 `ruff` 输出。
- 前端测试、lint、typecheck、format 和 build 输出。
- 8765 走查截图或可复跑步骤，注明未执行真实模型构建和真实删除。
- 重置命令 dry-run 的计数和备份路径；真实执行需用户确认并另行记录。
- 旧运行、旧构建和规则快照未伪造；未执行项写明边界。

## 证据

- 后端 `api` 分组 248 项通过（含任务规则激活、构建归属、任务树和旧数据删除测试）；`build` 分组 166 项通过；`ruff check app` 通过。
- 前端 395 项测试、lint、typecheck、format:check、build 通过。
- 8765 用新任务 `P1a 验证`（`n-0a57b5eb3352`）走查任务树“待接入”、任务详情空模板、规则抽屉任务规则身份、构建列表来源任务和运行详情任务规则文案；1280／390 无页面级横向溢出。
- 项目方验收通过后执行 `reset-content --yes`：删除 18,235 行，备份账本和规则目录到 `workbench/model-pool-config-2026-11-24/backups/`，保留设置、批次和分组，批次站点指针重置；8765 已重启为空工作台。
- 未执行真实模型构建、真实采集或真实删除之外的数据操作。

## 变更记录

- 2026-12-01：项目方确认“一个任务就是一个规则”，同站任务互不关联；旧任务和旧规则不迁移，验收后清空，保留批次和设置。创建 P1a spec，状态 `approved`。
- 2026-12-01：实现任务规则身份、构建归属、任务级激活、任务优先读模型、规则抽屉与构建候选卡、`reset-content` 命令；测试和 8765 走查通过，状态改为 `implemented`。
- 2026-12-01：项目方验收通过；执行旧内容清空并重启 8765，状态改为 `verified`。
