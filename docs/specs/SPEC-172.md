---
title: 任务规则修复、激活与复跑闭环
spec_id: SPEC-172
document_type: spec
status: verified
owner: OpenCode
design: ../117-任务即规则与任务数据简化设计.md
updated: 2026-12-21
---

# SPEC-172 任务规则修复、激活与复跑闭环

主路径复核发现，任务独占规则模型下修复闭环仍沿用旧 `site_rules` 生效指针：任务规则激活不会推进关联反馈，反馈复跑只读旧站点规则，采用校验也只核对 `site_rules`；候选继续修复还会把失败候选作为 `parent_version`，与激活门禁按当前生效版本校验冲突，并丢失原反馈关联。结果是 `修复 → 候选激活 → 复跑 → 采用` 在任务模型下无法走通，或复跑脱离任务归属与定向范围。

本切片只修复这条修复闭环及其血缘校验，不改变首次接入、手动运行、任务默认导出和性能专项的现有契约。相关设计见[任务即规则与任务数据简化设计](../117-任务即规则与任务数据简化设计.md)、[规则版本选择与任务数据维护设计](../119-规则版本选择与任务数据维护设计.md)和[规则修复与异常工作流](../34-规则修复与异常工作流.md)；候选继续修复的原始口径见[规则失效与重写链路设计](../65-采集中规则失效与重写链路设计.md)和 [SPEC-65A](SPEC-65A.md)。

## 任务与边界

`S/` 为 `app/src/ecom_crawler/runtime/store_rules.py`，`F/` 为 `app/src/ecom_crawler/web/feedback_api.py`，`SF/` 为 `app/src/ecom_crawler/runtime/store_feedback.py`，`W/` 为 `app/src/ecom_crawler/web/workbench_api.py`，`B/` 为 `app/src/ecom_crawler/builds.py` 与 `app/src/ecom_crawler/web/builds_api.py`，`FE/` 为 `app/frontend/src/features` 下的工作台与规则激活入口。

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 任务规则激活推进关联反馈 | OpenCode | VERIFIED | S、W、`app/tests/test_workbench.py` |
| T2 反馈复跑绑定原任务、当前规则与旧运行范围 | OpenCode | VERIFIED | F、`app/tests/test_workbench.py`、`app/tests/test_feedback.py` |
| T3 复跑采用校验兼容任务模型 | OpenCode | VERIFIED | SF、`app/tests/test_workbench.py` |
| T4 候选继续修复的激活血缘与反馈关联 | OpenCode | VERIFIED | B、S、`app/tests/test_builds.py`、`app/tests/test_workbench.py` |
| T5 前端激活后刷新反馈查询 | OpenCode | VERIFIED | FE、`app/frontend/src/features/workbench/WorkbenchRuleDrawer.test.tsx`、`app/frontend/src/features/workbench/WorkbenchTaskDetailPage.test.tsx`、`app/frontend/src/features/rules/RuleCandidateCard.test.tsx` |
| T6 文档与规格索引 | OpenCode | VERIFIED | 本页、`docs/specs/README.md`、`docs/15-交接.md` |

## 设计说明与机制图

修复闭环以任务定义 `workbench_task_defs` 为任务当前规则真源，`rule_versions` 记录版本、哈希和候选来源，构建记录 `builds` 保存关联反馈与回归基线，`workbench_task_runs` 把运行绑定回原任务。旧 `site_rules` 只服务未映射工作台任务的旧反馈；任务映射存在时不得再回退到旧站点指针。

任务规则激活与关联反馈状态在同一 `BEGIN IMMEDIATE` 事务内更新：激活请求、候选来源构建关联的反馈和显式提交的反馈先按站点与任务归属校验，只有仍为 `AWAITING_ACTIVATION` 的反馈才进入 `AWAITING_RERUN`；已关闭、已解决或其他状态的反馈不被改写。激活请求重放保持幂等，不重复写激活审计。

反馈复跑优先按原反馈运行所属工作台任务解析当前规则、文件哈希、包哈希和市场，运行必须再次绑定同一任务节点；旧运行来自定向补采或样本时，复跑保留 `seed_urls`、`discover=false`、`sample_url` 和 `run_scope` 等范围字段，避免定向复跑被读模型误判为完整正式运行。采用结果前按同一任务当前规则核对复跑任务的规则版本、哈希和完成结论；未映射工作台任务的旧反馈继续走 `site_rules` 兼容路径。

候选继续修复以失败候选为来源、以生效规则为回归基线。构建记录已通过 `request.regression_rule_version` 与 `regression_rule_sha256` 保存基线，激活门禁据此校验当前任务或站点规则，而不是强制 `RuleVersion.parent_version` 等于当前规则；`parent_version` 继续保留失败候选血缘。候选继续修复继承源构建的反馈关联，启动时把仍在 `TRIAGED` 的关联反馈置为 `REPAIRING`，完成或提前结束时沿用既有反馈状态流转。

```mermaid
flowchart LR
  A["修复构建产出候选"] --> B["激活任务规则并校验反馈归属"]
  B --> C["关联反馈进入待复跑"]
  C --> D["复跑绑定任务当前规则与旧运行范围"]
  D --> E["采用前核对任务当前规则"]
```

## 验收条件

- **AC-01 激活推进反馈（MUST）**：任务规则候选激活成功时，关联且仍为 `AWAITING_ACTIVATION` 的反馈在同一事务变为 `AWAITING_RERUN`；显式或来源构建关联到其他站点、其他任务或非本候选修复构建的反馈被拒绝且不改变规则指针；已解决、已关闭或其他状态的反馈不被修改；同一 `request_id` 重放仍返回原激活记录。
- **AC-02 复跑使用任务当前规则（MUST）**：映射到工作台任务的反馈复跑读取任务定义当前规则版本、文件路径与账本哈希，核对规则文件存在且 SHA-256 一致，不依赖也不写入 `site_rules`；复跑任务绑定原任务节点、市场与规则快照；规则缺失或哈希不一致返回 409 且不创建运行；未映射工作台任务的旧反馈仍按 `site_rules` 生效指针工作。
- **AC-03 复跑保留旧运行范围（MUST）**：原运行是定向补采或样本运行时，复跑任务保留 `seed_urls`、`discover=false`、`sample_url` 及 `run_scope` 等范围字段，后续任务数据读模型不会把复跑当成完整正式当前数据；原运行是完整正式运行时维持完整正式范围。
- **AC-04 采用校验任务归属（MUST）**：`POST /api/feedback/{id}/resolve` 将 `RERUN_PENDING` 反馈标为 `RESOLVED` 前，必须确认复跑任务已 `FINISHED/COMPLETED`、属于原任务节点、使用任务当前规则版本且规则哈希一致；规则已切换或复跑脱离任务时返回 `409 INVALID_FEEDBACK_STATE`；旧站点规则路径保持原校验。
- **AC-05 候选继续修复可激活（MUST）**：基于失败候选继续修复得到的新候选仍记录失败候选血缘和当前生效回归基线；激活时按构建记录的回归基线核对当前任务或站点规则，基线与当前一致可激活，当前已切换为其他规则时返回冲突；候选继续修复保留源构建的反馈关联，验证通过后反馈可进入待激活并在激活后待复跑，构建失败或取消时反馈回到可重试状态。
- **AC-06 前端刷新与兼容（MUST）**：任务规则激活和待确认更新应用后，前端失效相关反馈查询（`task-feedback`、`site-feedback`），使已打开或返回的任务详情能读到新的 `AWAITING_RERUN` 状态并显示“创建复跑”；既有规则抽屉、任务详情与规则候选卡交互文案和按钮条件不回归。
- **AC-07 验证与边界（MUST）**：新增后端与前端回归覆盖 AC-01 至 AC-06，修复前能复现失败、修复后通过；相关后端分组、`ruff`、前端 `npm run verify`、文档链接/示例/导出复核通过；不修改采集状态机、任务数据读模型默认导出选择、构建队列或自动激活策略。

## 验证方式与证据

- 后端使用 `app/tests/test_workbench.py` 的临时账本、合成规则和 `TestClient`，以及 `app/tests/test_builds.py` 的 `FakeBuildAdapter` 和脚本验证器；不调用真实模型或真实站点。
- 前端使用 Vitest 既有页面夹具与 fetch mock，验证激活后查询失效和既有交互不变。
- 文档运行链接、示例与导出复核；最终证据写入本页验证记录并同步[规格索引](README.md)与[交接](../15-交接.md)。
- 回退只需撤回本切片涉及的规则激活、复跑、采用、候选继承与前端失效改动及新增测试；无数据库迁移和规则文件格式变化，历史运行、候选和证据保留。

## 验证记录

2026-12-21，Windows、Python 3.13.13，基线 `e812f83`。实现落点：

- 任务规则激活在 `store_rules.activate_task_rule` 事务内校验站点与任务归属并推进仍为 `AWAITING_ACTIVATION` 的关联反馈；`workbench_api` 透传显式 `feedback_id`，来源构建记录的 `feedback_id`／`feedback_ids` 自动参与校验。
- 反馈复跑按映射工作台任务的当前规则、文件路径与账本 SHA-256 创建任务，核对规则身份后绑定原任务节点并保留定向／样本范围字段；未映射任务的旧反馈继续走 `site_rules`。采用前对任务映射校验复跑节点、完成结论、当前规则版本与哈希。
- 激活门禁使用构建记录 `regression_rule_version`／`regression_rule_sha256` 核对当前生效基线，`parent_version` 保留失败候选血缘；候选继续修复继承源构建反馈，启动时仅将仍为 `TRIAGED` 的关联反馈置为 `REPAIRING`，构建失败或取消回到 `TRIAGED`。
- 前端规则 drawers、规则页签与规则候选卡在更新任务规则后失效 `task-feedback`、`site-feedback` 查询。

| 项目 | 观察 | 判定 |
| --- | --- | --- |
| 修复前任务规则／复跑回归 | 新增回归在修改前 5 项失败：激活后反馈仍为 `AWAITING_ACTIVATION`、跨任务反馈未被拒绝、候选继续修复激活返回 `TASK_RULE_CONFLICT`、任务规则复跑返回 `RULE_NOT_ACTIVE`、规则文件改动未报 `RULE_HASH_MISMATCH` | 已复现 |
| 修复后定向回归 | 上述 5 项与既有激活／复跑／修复候选用例通过；候选继续修复端到端覆盖失败候选父版本、`regression_rule_version` 基线、反馈 `REPAIRING → AWAITING_ACTIVATION → AWAITING_RERUN` 与任务规则激活 | 通过 |
| 后端 `api` 分组 | 521 项通过，耗时 72.166 秒；含 `test_workbench` 113 项、`test_feedback` 7 项、`test_web` 75 项 | 通过 |
| 后端 `build` 分组 | 224 项通过，耗时 24.325 秒；含 `test_builds` 84 项 | 通过 |
| 静态检查 | `ruff check app` 全部通过 | 通过 |
| 前端提交门 | `npm run verify`：125 个测试文件、865 项测试通过；lint、typecheck、design:check、format:check、bundle 均通过 | 通过 |
| 文档检查 | `check_docs_links.py --require-tracked` 通过 326 个文件、3452 条链接；`check_examples.py` 通过；文档导出 ZIP 338 个文件并复核通过；`git diff --check` 通过 | 通过 |
| 常驻入口 | `serve_dev.py restart` 后 PID 18748，代码 `e812f83d dirty` 与工作区一致；`/api/health`、`/api/system`、`/api/workbench/tree`（2 个任务节点）、`/workbench`、两个任务详情与规则接口、`/api/feedback` 均返回 200；前端构建资源 `index-p3H3PosL.js` 与 `index-Bi77Ubr4.css` 返回 200 | 通过 |

### 边界与回退

未调用真实模型或真实站点；不改变采集状态机、任务数据默认导出、首次接入自动采集、自动激活策略或数据库结构。旧 `site_rules` 兼容路径保留并由现有测试覆盖。回退撤回本切片后端、前端与测试改动即可，无数据迁移，历史构建、候选、反馈与运行保留。验收前状态为 `implemented`。

2026-12-21 项目方验收通过。