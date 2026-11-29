---
title: 批次启动按任务绑定与旧任务物化
spec_id: SPEC-66A
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-29
design_doc: ../66-任务运行与规则版本模型设计.md
---

# SPEC-66A 批次启动按任务绑定与旧任务物化

## 用户结果

批次启动不再按站点生效规则重新选版。批次内已经有任务定义的站点，按该任务自己固定的规则版本、采集模式和限额启动；新运行进入该任务的运行历史，任务树和任务导出能看到它。

旧任务缺少显式限额时，第一次按新逻辑启动会沿用批次/全局默认并写回任务，任务自此自包含。批次里还没有任务定义的站点继续按原有批次流程启动，避免破坏只通过批次 API 使用的场景。

试采转正式不再靠启动参数静默覆盖任务配置：批次启动的“转正式”会先把组内任务模式更新为正式，再按任务配置启动；没有可启动任务时批次仍保持试采。

用户界面把“批次”统一称为“分组”，明确它只是创建和导出分组，不是运行单位；内部表名、`batch_id` 和 API 字段保持不变。

## 非目标

- 不把双击任务改为任务详情页；任务详情路由、启动预览和旧版本启动确认放在后续切片。
- 不实现目录右键导出、跨任务合并表、导出筛选和批量更新任务版本。
- 不改变运行状态机、计数口径、规则版本账本、构建验证门禁和批次交付指针语义。
- 不删除、合并或迁移已有重复任务；不清理历史批次或运行。
- 不把批次表、`batch_id`、`batch_sites` 或 API 路径改名为 group；只改用户可见文案。
- 不实现真实站点采集、真实模型调用或新的构建能力。

## 已确认与假设

- 用户已在 2026-11-29 确认任务独立模型，并选择先做“批次启动按任务绑定”。
- 用户选择旧批次任务缺少显式模式/限额时“沿用批次默认并写回”。
- 用户选择用户可见文案改叫“分组”，内部 `batch` 命名保持兼容。
- 批次内已经有 `workbench_task_defs` 的站点，以任务绑定为准；没有任务定义的站点走原有批次逻辑。
- 任务绑定版本允许 `active`、`candidate`、`superseded`；`rejected`、`retired` 阻止启动并要求先更新任务。
- 任务定义 `limits` 为空对象时视为“未显式配置”，首次启动写回有效限额；部分字段缺失时只为本次运行补默认值，不写回，避免冻结用户已有配置。
- 批次启动新运行必须同时写入 `workbench_task_runs`，否则任务树、任务导出和运行历史看不到这次运行。

## 约束与 Oracle

- 批次启动不得调用 `match_target` 为有任务定义的站点重新选版。
- 有任务定义的站点启动时，规则文件、版本号和哈希必须以任务绑定为准；文件缺失、版本不符或哈希不一致时跳过并给出可读原因。
- 启动新运行不得改写旧运行、旧结果或历史交付；只更新该批次站点的当前任务指针。
- 旧任务限额物化只发生一次，且只在 `limits_json` 为空时写回；写回内容必须等于本次运行实际使用的限额。
- 试采转正式只在至少一个任务实际启动时把批次模式改为正式；没有可启动任务时保持试采。
- 批次站点没有任务定义时，原有批次启动行为保持不变；这是兼容路径，不是新任务模型的默认路径。
- 用户可见文案用“分组”，内部字段和 API 仍用 `batch`；测试和文档说明两者对应关系。
- Oracle 是 API 响应、SQLite 账本中的任务/运行/任务定义记录、前端可观察状态、定向测试和真实 8765 入口，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 批次站点已有任务定义且绑定 `superseded` 版本时，批次启动使用任务绑定版本，不使用站点当前生效版本；新运行的 `plan_id`、`plan_version`、`rule_path`、`rule_sha256` 与任务定义一致。 |
| AC-02 | MUST | 批次启动创建的新运行写入 `workbench_task_runs`，任务树的 `current_run`、任务运行历史和任务导出能看到它；`batch_sites.task_id` 更新，`delivery_task_id` 在启动时不被清空或改写。 |
| AC-03 | MUST | 旧任务定义 `limits_json` 为空时，首次启动使用任务模式对应的默认限额，并把同一组有效限额写回任务定义；响应和运行均能看出物化结果。部分已有字段时只为缺失项补默认值，不写回。 |
| AC-04 | MUST | 任务定义的 `collection_mode` 与批次模式不同时，以任务模式启动；`promote_trial=true` 时先把可启动任务更新为正式，再启动正式运行；没有可启动任务时批次仍为试采。 |
| AC-05 | MUST | 任务绑定版本为 `rejected` 或 `retired`、规则文件缺失、版本不一致或哈希不一致时，站点被跳过并返回可读原因，不创建运行；`active`、`candidate`、`superseded` 可以启动。 |
| AC-06 | MUST | 批次站点没有任务定义时，原有批次启动、限额和选版行为保持不变；已有批次测试不因本切片失效。 |
| AC-07 | MUST | 工作台里“新建批次／添加已有批次／批次名称／批次加入结果”等用户可见文案改为“分组”，内部 `batch_id`、API 和数据库字段不变；对应前端测试通过。 |
| AC-08 | MUST | 后端受影响分组、`ruff`、前端 lint／typecheck／test／format／build、文档链接和导出通过；8765 加载新构建并走查分组文案；证据写入仓库外 `workbench/spec-66a-batch-binding-20261129/`。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 任务绑定启动 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/src/ecom_crawler/runtime/store.py`、`app/tests/test_batches.py`、`app/tests/test_workbench.py` | 规则账本语义、运行状态机、批次交付指针 | — | 有任务定义时按任务规则/模式/限额启动；无定义时走兼容路径 | `api -k "Batch or Workbench"` | 测试 | VERIFIED |
| T-02 旧限额物化 | OpenCode | `app/src/ecom_crawler/runtime/store.py`、`app/src/ecom_crawler/web/app.py`、`app/tests/test_batches.py` | 已有显式限额、用户手工配置 | T-01 | 空限额首次启动写回；部分限额不写回 | 定向测试 | 测试 | VERIFIED |
| T-03 试采转正式 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/src/ecom_crawler/runtime/store.py`、`app/tests/test_batches.py` | 批次归档、交付指针、旧运行 | T-01 | 任务模式更新与启动同事务；无任务时保持试采 | 定向测试 | 测试 | VERIFIED |
| T-04 分组文案 | OpenCode | `app/frontend/src/features/workbench/WorkbenchBatchDialogs.tsx`、`WorkbenchPage.tsx`、相关测试 | API、数据库、内部类型名 | T-01 | 用户可见文案统一为分组；测试同步 | 前端测试 | 测试和截图 | VERIFIED |
| T-05 文档同步 | OpenCode | `docs/15-交接.md`、`docs/49-任务树与最近任务工作台设计.md`、`docs/66-任务运行与规则版本模型设计.md`、`docs/specs/README.md`、本 spec | 其他设计页、历史验收 | T-01～T-04 | 口径一致，链接和导出通过 | 文档检查 | 命令输出 | VERIFIED |
| T-06 8765 走查 | OpenCode | 仅证据目录 | 真实账本写操作、真实站点采集 | T-01～T-05 | 8765 显示分组文案；任务树和运行历史可读；不执行真实批次启动 | 浏览器走查 | `workbench/spec-66a-batch-binding-20261129/` | VERIFIED |

## 验证计划

- 后端定向：`python -m uv run --project app --extra dev pytest app/tests/test_batches.py app/tests/test_workbench.py -q`，再跑受影响分组和 `ruff`。
- 前端：`npm run lint`、`npm run typecheck`、`npm test -- --run`、`npm run format:check`、`npm run build`。
- 文档：`python scripts/check_docs_links.py --require-tracked`、`python scripts/export_docs.py`、`python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip`。
- 8765：加载当前构建，走查“新建分组／添加已有分组”文案和任务树运行历史；不执行真实批次启动或真实采集。

## 停止条件

- 任务绑定规则文件不可用、版本哈希与账本不一致时停止该站点，不创建运行。
- 批次站点与任务定义归属不一致、同一站点存在多个任务定义且无法确定批次绑定时停止并报告，不猜测。
- 旧任务物化会覆盖已有显式限额时停止，保留用户配置。
- 同一失败重复两次、并行改动冲突或规格歧义时停下报告。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 批次不重新选版 | `web/app.py` | `test_batch_start_uses_task_bound_rule_when_site_rule_moves` | `BatchApiTests` | PASS |
| AC-02 | 新运行进入任务历史 | `web/app.py`、`runtime/store.py` | 同上断言 `workbench_task_runs` 和 `batch_sites.task_id` | `BatchApiTests` | PASS |
| AC-03 | 空限额物化一次 | `web/app.py`、`runtime/store.py` | `test_batch_start_materializes_empty_task_limits_once` | `BatchApiTests` | PASS |
| AC-04 | 任务模式优先与转正式 | `web/app.py`、`runtime/store.py` | `test_batch_start_uses_task_mode_when_batch_mode_differs`、`test_batch_promote_updates_task_mode_and_batch` | `BatchApiTests` | PASS |
| AC-05 | 停用/异常版本跳过 | `web/app.py` | `test_batch_start_skips_retired_task_rule`；文件/哈希检查由 `bound_rule_for` 覆盖 | `BatchApiTests` | PASS |
| AC-06 | 无任务定义保持兼容 | `web/app.py` | 既有 `test_start_uses_active_rule_after_activation_and_rollback` 等批次用例 | `test_batches` 36 项 | PASS |
| AC-07 | 用户可见“分组” | 前端工作台/任务文案 | 306 项前端测试；8765 新建菜单和两个对话框 | 截图 | PASS |
| AC-08 | 仓库门禁与真实入口 | 全部改动 | API 194 项、`all -q` 719 项、ruff、前端 306 项和构建、文档检查、8765 | 命令输出和证据 | PASS |

## 实现与验证

2026-11-29 完成：

- 批次启动先按 `(batch_id, site_key)` 找任务定义；找到后使用任务固定的规则版本、模式和限额，不再调用 `match_target` 为这些站点重新选版。
- 任务绑定规则在启动前核对账本状态、文件存在、`rule_id`／`rule_version`、哈希、任务类型和市场；`rejected`／`retired`、文件缺失、版本或哈希不一致时跳过并返回原因。
- `create_task_for_site` 增加 `workbench_node_id`，在同一事务内写入 `workbench_task_runs`、更新 `batch_sites.task_id` 和任务定义的 `collection_mode`／`limits_json`；启动不改写 `delivery_task_id`。
- 任务 `limits_json` 为空时，首次启动把本次使用的 `max_urls`／`max_products`／`max_seconds` 写回；部分已有字段只补本次运行默认值，不写回。
- 任务模式与批次模式不同时按任务模式启动；`promote_trial` 先更新可启动任务为正式，再启动正式运行；没有可启动任务时批次保持试采。
- 没有任务定义的批次站点保留原有 `match_target` 路径，既有批次 API 用例未改动语义。
- 工作台用户可见文案把批次改为“分组”，覆盖新建/添加菜单、分组弹窗、清理、克隆、反馈和站点下一步提示；内部 `batch`、`batch_id` 和 API 不变。
- 后端 API 分组 194 项、`all -q` 719 项（161 + 167 + 182 + 209）和 `ruff` 通过；前端 306 项、lint、typecheck、format、build 通过；文档链接和导出复核通过。
- 8765 已加载前端构建：新建菜单显示「添加已有分组」「新建分组」，两个对话框标题和字段已切换；未提交创建或添加。
- 8765 后端未重启：走查时两个任务仍在 `RUNNING`，没有为加载本次后端改动中断服务；批次绑定行为由自动化测试覆盖，未在真实账本执行。
- 证据在仓库外 `workbench/spec-66a-batch-binding-20261129/`。

## 验收记录

2026-11-29 项目方验收通过：批次启动按任务绑定、空限额首次物化、任务模式优先、试采转正式和“分组”文案符合预期。验收基于 97 项定向测试、719 项后端全量、306 项前端测试和 8765 分组文案走查；8765 后端因两个任务仍在运行未重启，未在真实账本执行批次启动或物化。

## 变更记录

- 2026-11-29：创建并确认范围；用户选择先做批次启动按任务绑定，旧任务空限额“沿用默认并写回”，用户可见文案改叫“分组”。
- 2026-11-29：实现和自动验证完成；spec 状态 `implemented`，等待项目方验收。8765 只走查前端分组文案，后端未重启。
- 2026-11-29：项目方验收通过；spec 状态改为 `verified`。未在真实账本执行批次启动或物化。
