---
title: 任务规则用户层简化
spec_id: SPEC-117A
document_type: spec
status: draft
owner: OpenCode
design: ../117-任务即规则与任务数据简化设计.md
updated: 2026-12-05
---

# SPEC-117A：任务规则用户层简化

> **状态（2026-12-05）**：draft，待项目方确认后转 `approved`。本切片只改任务规则的读模型、应用／恢复接口和前端规则入口；不改任务数据归属、运行状态机、采集执行器、规则 schema 或构建验证门禁。任务数据由 [SPEC-117B](SPEC-117B.md) 承接。

## 目标

让用户看到“任务只有一条当前规则”，不再管理规则版本：

- 新建任务得到空规则；首次构建通过后自动成为当前规则。
- 后续修复／重写通过后只显示一条“规则更新待确认”，确认一次后替换。
- 不显示规则版本列表、不提供“使用此版本”或“删除版本”。
- 内部保留 `rule_versions`、激活审计和运行快照；提供“恢复上一版”。

## 非目标

- 不改任务当前数据的口径、任务树数据量或清空数据；这些属于 SPEC-117B。
- 不删除 `rule_versions`、`task_rule_activations` 或历史运行。
- 不改变构建状态机、验证算法、规则安装路径、运行快照字段和 worker。
- 不改变试采／正式模式、定向补采、样本运行和运行删除语义。
- 不做旧站点规则或批次指针迁移。
- 不在本切片调用真实模型或创建真实采集；真实构建按预算单独授权。

## 已确认决策

| 决策 | 采用方案 | 不采用 |
| --- | --- | --- |
| 任务与规则 | 一个任务只有一条当前规则；新建即空规则 | 任务内保留多个用户可选版本 |
| 首次构建 | 验证通过自动应用 | 首次也要人工激活 |
| 后续构建 | 验证通过显示“规则更新待确认”，确认一次后替换 | 全部自动替换；或继续走版本列表激活 |
| 内部历史 | 保留修订和运行快照；提供恢复上一版 | 删除规则历史；或继续提供完整版本浏览器 |
| 规则版本删除 | 用户层下线 | 继续在规则抽屉提供删除版本 |

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 任务规则读模型 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/src/ecom_crawler/runtime/store.py`、`app/tests/test_workbench.py`、`app/tests/test_api.py`（按实际用例如需） | 数据库破坏性迁移、规则文件格式、运行快照 | 现有 P1a 任务规则指针和 `task_rule_activations` | `GET /api/workbench/tasks/{node_id}/rules` 默认返回 `current`、`pending_update`、`previous`、`can_restore`；版本列表只保留审计查询或兼容字段；旧任务可读 |
| T-02 应用与恢复 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/src/ecom_crawler/runtime/store.py`、`app/src/ecom_crawler/builds.py`、对应测试 | 构建验证门禁、运行状态机、规则安装路径 | T-01 | 后续构建可通过一次确认应用；应用时归档旧当前规则和其他旧候选；`restore-previous` 有门禁、幂等和审计 |
| T-03 前端规则入口 | OpenCode | `app/frontend/src/features/workbench/WorkbenchRuleDrawer.tsx`、`WorkbenchTaskDetailPage.tsx`、`app/frontend/src/features/builds/BuildDetailPage.tsx`、`app/frontend/src/features/rules/RuleCandidateCard.tsx`、`app/frontend/src/features/workbench/WorkbenchStartDialogs.tsx`、`app/frontend/src/lib/api.ts`、对应测试 | 任务数据区、任务树数据量、CSV 预览 | T-01、T-02 | 规则抽屉和任务详情只显示当前规则与待更新；不显示版本列表／使用此版本／删除版本；构建候选卡改为“更新任务规则”；启动预览不提供版本选择 |
| T-04 验证与文档 | OpenCode | 本 spec、设计文档、`docs/specs/README.md`、`docs/README.md`、`docs/15-交接.md` | 历史验收、真实采集数据、OpenAPI 以外的非必要契约变化 | T-01～T-03 | 后端相关分组、`ruff`、前端测试、lint、typecheck、format、build、文档检查和 8765 走查通过 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）由协调者更新。本切片不创建真实采集、不调用模型、不写业务数据。

## 接口与行为

### 任务规则读模型

`GET /api/workbench/tasks/{node_id}/rules` 默认返回：

```json
{
  "node_id": "n-...",
  "rule_id": "task-n-...",
  "current": {
    "rule_version": "2026.12.05-2",
    "sha256": "...",
    "updated_at": "2026-12-05T...",
    "source_build_id": "build-...",
    "activated_at": "2026-12-05T..."
  },
  "pending_update": {
    "rule_version": "2026.12.05-3",
    "sha256": "...",
    "source_build_id": "build-...",
    "validation_status": "PASSED",
    "change_summary": {}
  },
  "previous": {
    "rule_version": "2026.12.05-1",
    "sha256": "..."
  },
  "can_restore": true
}
```

- `pending_update` 只取最新一条可应用候选；没有则为 `null`。
- `previous` 只取最近一次替换的来源；没有则为 `null`。
- 全量版本列表移入审计查询或保留兼容字段，前端主路径不使用。
- `needs_update`／`result_stale` 保留为兼容字段时，按新读模型计算，不改变旧客户端语义。

### 应用规则更新

- 继续使用 `POST /api/workbench/tasks/{node_id}/rule/activate`，语义收敛为“应用规则更新”；请求继续带 `rule_version`、`expected_current_version` 和 `request_id`。
- 应用前置条件沿用现有门禁：任务归属、验证通过、证据哈希、文件哈希、候选冒烟、无活跃运行、无活跃构建。
- 事务内更新任务当前规则、旧当前规则归档、其他未应用候选归档、写 `task_rule_activations`。
- 同一 `request_id` 重放返回同一结果；期望当前版本不一致返回 409。
- 首次构建自动应用继续由 `builds.py` 的 `auto_activate` 路径完成，前端不新增首次激活按钮。

### 恢复上一版

新增 `POST /api/workbench/tasks/{node_id}/rule/restore-previous`：

- 请求带 `request_id`、`expected_current_version` 和可选 `reason`。
- 只接受最近一次替换的来源版本；文件缺失、哈希不一致、验证证据不足、任务有活跃运行或构建时拒绝。
- 事务内切换当前规则、写激活审计，动作记为 `restore`；不新增用户可见版本记录。
- 同一 `request_id` 重放返回同一结果；没有可恢复版本时返回明确的 409／404 语义。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 任务详情和规则抽屉只显示一条当前规则；不出现版本列表、“使用此版本”“激活并设为任务”“删除版本”。 |
| AC-02 | MUST | 新建任务规则为空；首次构建验证通过后自动成为当前规则，界面不要求再点激活。 |
| AC-03 | MUST | 后续修复／重写验证通过后只出现一条“规则更新待确认”；确认一次后当前规则替换，旧规则进入内部修订；构建失败或验证不通过时当前规则不变。 |
| AC-04 | MUST | 有可恢复上一版时可执行“恢复上一版”；活跃运行或构建、文件缺失、哈希不一致时拒绝；恢复写审计且不暴露版本列表。 |
| AC-05 | MUST | 启动和运行只使用任务当前规则；运行快照保留规则身份、修订标签和哈希；旧运行不因当前规则变化而改写。 |
| AC-06 | MUST | 应用新规则时其他旧候选进入内部归档；不删除构建记录、规则文件或历史运行；旧任务、旧规则和旧激活记录可读。 |
| AC-07 | MUST | 不做破坏性数据库迁移；不改变规则 schema、构建验证门禁、运行状态机和 worker。 |
| AC-08 | MUST | 后端相关分组和 `ruff`、前端全量测试、lint、typecheck、format:check、build 通过；文档链接、示例、导出与复核通过；8765 走查无控制台项目错误，1280／390 无页面级横向溢出。 |
| AC-09 | MUST | 未调用真实模型、未创建真实采集；真实构建和真实规则更新按预算单独授权。 |

## 验证

实现后执行，证据写回本 spec：

- 后端：按[测试策略](../23-测试策略.md#后端测试怎么跑)选 `api`、`build`、`quick` 或受影响分组；至少覆盖任务规则读模型、应用、恢复、并发冲突和旧数据兼容。
- 静态检查：`python -m uv run --project app --extra dev --frozen ruff check app`。
- 前端：`cd app/frontend` 后运行 `npm run lint`、`npm run typecheck`、`npm test`、`npm run format:check`、`npm run build`。
- 文档：`python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、`python scripts/export_docs.py`、`python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip`。
- 8765：用现有任务和构建走查规则抽屉、任务详情、构建候选卡和启动预览；不新建真实采集，不调用模型。

### AC 对应

| AC | 证据 | 状态 |
| --- | --- | --- |
| AC-01～AC-06 | 实现后补组件／接口测试和 8765 走查 | 待实现 |
| AC-07 | `git diff` 检查数据库、规则 schema、构建验证和运行状态机 | 待实现 |
| AC-08 | 测试、静态检查、文档检查和 8765 走查记录 | 待实现 |
| AC-09 | 构建记录和运行记录检查，确认无真实模型／采集调用 | 待实现 |

## 风险与回滚

- 旧候选被隐藏后如果用户仍需要选择历史版本，只能走构建审计或“恢复上一版”；这是本切片的明确取舍。
- 应用时归档其他候选会改变 `rule_versions` 状态；实现前确认不破坏旧运行的哈希解释，归档只改状态，不改文件。
- 恢复上一版依赖旧规则文件和验证证据；文件缺失时明确不可用，不伪造。
- 前端回退可以恢复版本列表和旧规则抽屉；后端兼容字段保留，数据库不要求回滚。
- 如果一次应用事务失败，任务当前规则、候选状态和审计必须整体回滚，不能只改一半。

## 关联文档

- [任务即规则与任务数据简化设计](../117-任务即规则与任务数据简化设计.md)
- [ADR 0046：任务即规则与任务数据归属](../adr/0046-任务即规则与任务数据归属.md)
- [SPEC-117B：任务数据归属与当前数据集](SPEC-117B.md)
- [任务自带规则 P1a 设计](../82-任务自带规则P1a设计.md)
- [任务树、运行归属与试采转正式设计](../92-任务树与运行模式边界设计.md)
- [工作台规则与修复抽屉设计](../61-工作台规则与修复抽屉设计.md)
