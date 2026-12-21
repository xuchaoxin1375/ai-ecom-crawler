---
title: 构建与运行的目标市场与语言快照
spec_id: SPEC-179
document_type: spec
status: implemented
owner: OpenCode
design: ../33-用户工作流与前端信息架构.md
updated: 2026-12-21
---

# SPEC-179 构建与运行的目标市场与语言快照

操作员创建任务时默认只确认站点所属国家，语言、市场和币种按国家取默认值或由构建按站点实际页面判断；每次运行应能追到目标市场、语言、规则版本与结果。当前实现未形成统一的目标解析与快照：构建目标在恢复时重新读取可变任务定义，未填语言／市场时被写成 `UNKNOWN`／`en-US` 假值，构建验证只核对市场与币种不核对语言，运行没有语言快照且正常完成与提前停止的结果 `market`／`locale` 来源不一致，运行期语言校验也只读规则自己的 locale。任务是法国站时可能构建出另一种语言的规则并通过验证，之后所有运行都按错误语言采集或检查。

本切片建立“有效目标解析一次、构建与运行各自快照”的机制；不改变规则 DSL、发现分页、采集执行器计数或任务数据导出选择。

## 当前实现与证据

2026-12-21 只读代码核对：

- `app/src/ecom_crawler/builds.py` 的 `BuildManager.target_for_record` 在构建记录带 `origin_task_id` 时优先按当前 `workbench_task_defs` 重建目标，只有回退分支才读取 `record.request["target"]`；构建启动时虽然已把国家／语言／市场写入 `request["target"]`，但在途构建的领取、恢复、验证和自动采集都会读到任务之后被编辑的新值。
- 同一文件构造 `BuildTask.site` 时把缺失市场写成 `"UNKNOWN"`、缺失语言写成 `"en-US"`；构建简报和验证使用这些假值。主机验证只比较 `target.market` 与规则 `site.market`、规则币种与 `MARKET_CURRENCY`，未比较任务语言与规则 `site.locale`。
- `app/src/ecom_crawler/web/workbench_api.py` 的普通启动只写 `task.market = definition.market or task.market`，不写入语言；`start_workbench_task` 只校验规则市场与任务市场，不校验语言。启动预览直接返回任务定义字段，没有有效目标解析。
- `app/src/ecom_crawler/runtime/runner.py` 的完成结果取规则 `site.market`／`site.locale`，`language_check` 的预期语言也只取规则 `site.locale`／`language`；`app/src/ecom_crawler/runtime/worker.py` 的提前停止结果取 `task.market` 与 `task.input["locale"]`，而该键在运行创建路径中从未赋值，同一运行不同结束路径会得到不同或空的 `locale`。
- `docs/33` 与 `docs/49` 明确国家是任务主要输入，语言／市场留空时不在前端推断，由构建按站点实际语言和币种判断；核心校验是预期语言与页面实际语言一致。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 有效目标解析与构建目标快照 | OpenCode | IMPLEMENTED | `app/src/ecom_crawler/runtime/models.py`、`app/src/ecom_crawler/builds.py`、`app/src/ecom_crawler/runtime/target.py`、`app/tests/test_builds.py` |
| T2 构建与启动校验规则市场、币种与语言 | OpenCode | IMPLEMENTED | `app/src/ecom_crawler/builds.py`、`app/src/ecom_crawler/web/workbench_api.py`、`app/src/ecom_crawler/web/workbench_views.py`、`app/tests/test_builds.py`、`app/tests/test_workbench.py` |
| T3 运行目标快照与结果一致性 | OpenCode | IMPLEMENTED | `app/src/ecom_crawler/execution.py`、`app/src/ecom_crawler/web/workbench_api.py`、`app/src/ecom_crawler/web/feedback_api.py`、`app/src/ecom_crawler/runtime/runner.py`、`app/src/ecom_crawler/runtime/worker.py`、`app/tests/test_execution.py`、`app/tests/test_workbench.py` |
| T4 运行期语言校验与文档收口 | OpenCode | IMPLEMENTED | `app/src/ecom_crawler/runtime/runner.py`、`app/tests/test_control_flow.py`、`docs/09-任务状态与计数契约.md`、`docs/19-采集规则与任务运行时.md`、`docs/33-用户工作流与前端信息架构.md`、`docs/49-任务树与最近任务工作台设计.md`、本页 |

`app/src/ecom_crawler/builds.py` 的自动采集分支在 [SPEC-177](SPEC-177.md) 已调整限额与浏览器许可；本切片只补充目标快照：自动采集沿用构建快照的目标市场与语言，若任务当前国家／语言／市场已与构建快照不一致则跳过并记录原因，不用不匹配的规则创建运行。允许修改路径不含规则 DSL、验证器字段选择算法、任务导出、清理套餐与构建队列状态机。

## 设计说明与机制图

新增统一的有效目标解析入口：输入任务定义，保留操作员显式填写的国家、语言、市场；缺市场时按国家代码取默认市场（与 `MARKET_CURRENCY` 已登记市场一致），缺语言时对单一主语言市场取该语言区域标签（如 `FR→fr-FR`、`DE→de-DE`、`GB→en-GB`），多语言市场或未登记国家不猜测，标为按站点实际页面判断；币种继续由市场映射，不靠汇率或出口 IP 猜。解析结果只作快照与校验，不回写覆盖任务原字段；启动预览展示将使用的有效值或“按站点实际判断”。

构建受理时把原始输入与有效目标写入构建记录的目标快照；构建领取、恢复、验证与自动采集都读取该快照，不再从当前任务定义重建。构建任务与简报不再写入 `UNKNOWN`／`en-US` 假值，缺失字段明确标注由站点判断。主机验证时：目标市场已确定则规则 `site.market` 必须一致，币种按现有规则核对；目标语言已确定则规则 `site.locale` 主语言标签必须一致（沿用 `en-GB` 与 `en` 视为匹配的口径），不一致时构建失败并要求修正规则；目标字段缺失时，规则声明的市场／语言／币种成为本次有效目标记录在验证结果中。普通启动、激活与反馈复跑前同样核对规则与任务有效目标的市场、币种和语言，不一致返回 `409` 不创建运行。

新运行（工作台普通启动、接入自动采集、反馈复跑）创建时冻结有效目标的市场与语言到运行快照（`Task.market` 与 `task.input`／`request_json` 的快照字段）。`task-result.json` 在正常完成、部分完成、失败与取消路径统一从该快照输出 `market`／`locale`；缺快照的历史运行回退规则 `site` 值，不重写历史。运行期 `language_check` 的预期语言优先取运行快照语言，缺失时回退规则 `site.locale`；页面实际语言识别、alternates、建议入口与 `LANGUAGE_MISMATCH` 停止行为不变。

```mermaid
flowchart LR
  A["任务：国家与可选语言市场"] --> B["解析有效目标"]
  B --> C["构建启动：冻结目标快照"]
  C --> D["构建与恢复验证<br/>只读该快照"]
  D --> E{"规则市场币种语言<br/>与快照兼容？"}
  E -->|否| F["验证失败并给出差异"]
  E -->|是| G["运行创建：冻结有效目标快照"]
  G --> H["执行与结果统一使用快照<br/>language_check 与 market/locale"]
```

## 验收条件

- **AC-01 有效目标解析（MUST）**：任务只填国家且属于已登记单主语言市场时，解析出默认市场、语言区域标签与币种；显式填写的语言／市场优先于国家默认；多语言市场或未登记国家未指定语言时不猜测，启动预览明确显示按站点实际页面判断；解析不回写任务字段。未填任何目标字段的旧任务保持“按站点判断”兼容。
- **AC-02 构建目标快照冻结（MUST）**：构建受理时保存原始输入与有效目标快照；构建领取、恢复、验证和自动采集使用同一快照。构建期间把任务国家、语言、市场改为其他值，不改变在途构建的简报、验证目标或规则校验结果；自动采集发现任务当前目标已变化时跳过并记录原因，不创建不匹配运行。旧构建记录缺少目标快照时按现有逻辑兼容读取，不重写历史。
- **AC-03 构建与启动校验语言（MUST）**：目标市场／语言已确定时，构建验证拒绝规则 `site.market`、`site.currency` 或 `site.locale` 主语言与有效目标不一致的候选，错误说明预期与实际值；目标字段缺失时记录规则解析出的有效市场／语言／币种。普通启动、规则激活前核对与反馈复跑在规则与任务有效目标不一致时返回 `409`（市场沿用 `SITE_MARKET_MISMATCH`，语言新增明确错误码如 `SITE_LANGUAGE_MISMATCH`）且不创建运行；`en-GB` 与 `en` 等主语言匹配规则保持一致。
- **AC-04 运行快照与结果一致（MUST）**：工作台启动、接入自动采集与反馈复跑创建的新运行在任务输入与请求快照中记录有效市场与语言；这些运行无论正常完成、部分完成、失败还是取消，`task-result.json` 的 `market` 与 `locale` 都来自同一运行快照，不随规则文件后续变化或结束路径不同而漂移；缺快照的历史运行仍按规则 `site` 值回退。运行摘要／详情能读到该运行的目标市场与语言。
- **AC-05 运行期语言校验（MUST）**：`language_check` 的预期语言优先使用运行快照语言，快照缺失时回退规则 `site.locale`／`language`；首次 HTML 导航页与首次 HTML 商品页各检查一次、实际语言来源顺序、`unknown` 不停止、`hreflang` alternates 与 `suggested_url` 生成、`LANGUAGE_MISMATCH` 停止与 `stop_detail_code=language_mismatch` 均保持现有口径。任务语言与规则 locale 不一致的规则不再能通过构建或启动进入运行。
- **AC-06 兼容与回归（MUST）**：旧任务、旧构建、旧运行与旧结果保持可读，无数据库结构迁移或历史重写；既有显式市场／语言任务行为不退化；前端任务表单不新增必填项，编辑与启动预览展示与现有布局兼容。补后端回归覆盖目标解析、构建快照冻结、语言／市场校验、运行结果一致性与 `language_check` 快照优先，修复前能复现假默认值、快照漂移与结果 locale 不一致；相关后端分组、`ruff check app`、前端受影响测试与 `npm run verify`、文档检查与导出复核通过；不调用真实模型或站点。

## 验证方式与证据

- 后端使用 `app/tests/test_builds.py` 的 `FakeBuildAdapter`、`TestClient` 与临时账本，构造只填国家、显式多语言、构建中编辑任务、规则 locale 不一致与多结束路径场景；运行执行使用现有本地 HTTP fixture 与临时账本。
- 文档改动后运行链接、示例与导出复核；真实站点语言与市场结果不在本切片自动验证范围内，按现有授权边界另行实测。
- 验证记录写入本页并同步规格索引与交接；回退撤回目标解析、构建／运行快照与校验改动即可，旧记录按回退兼容读取，无历史数据变化。

## 验证记录

2026-12-21，Windows、Python 3.13，基线 `5233490`，使用本地临时账本、`TestClient`、`FakeBuildAdapter` 与本地 HTTP fixture；未调用真实模型或真实站点。

实现落点：

- **有效目标解析**。`runtime/models.py` 新增 `EffectiveTarget` 并附在 `BuildTarget` 上；`runtime/target.py` 统一维护 `MARKET_CURRENCY`、`MARKET_DEFAULT_LOCALES`、`resolve_effective_target`、`target_rule_mismatches`／`target_mismatch_message`、`effective_target_changed` 与 `run_target_values`。显式语言／市场优先；缺市场按已登记国家代码取默认市场，缺语言只对已登记单一主语言市场取默认区域标签；多语言市场与未登记国家不猜测并标记由站点判断。`builds.py` 保留 `MARKET_CURRENCY` 导出，任务原字段不被改写。
- **构建目标快照冻结**。`builds.py` 的 `start` 在 `request.target` 保存原始输入并新增 `request.target_snapshot`（有效市场、语言、币种及来源）；`target_for_record` 优先读取该快照的国家／语言／市场／有效目标，仅在快照缺失时按既有顺序兼容读取；当前任务仅补充规则指针、就绪状态、代理、备注、品类与模式等运行元数据，以便重新构建和改写复用当前规则指针。`BuildTask.site` 与构建／修复／重写简报改用有效目标，不再写入 `UNKNOWN`／`en-US`，缺失字段写为 `determined from the site`。主机验证按固定目标核对规则市场、币种与主语言并记录 `validation.market`／`locale`／`currency`（目标缺失时取规则声明值）。自动采集在创建运行前比较构建快照与任务当前有效目标，变化时记录 `validation.auto_collect.status=skipped` 与原因；未变化时把快照市场和语言传给 `execution.build_task` 并写入运行。
- **启动、激活与反馈复跑校验**。`web/workbench_views.py` 启动预览返回有效 `market`／`language`／`currency` 与 `effective_target`（来源、`market_by_site`／`locale_by_site`），并对规则市场／币种／语言不匹配生成阻断项；`web/workbench_api.py` 的普通启动、任务规则激活、切换版本与恢复上一版，以及 `web/feedback_api.py` 的反馈复跑均用同一差异检查返回 `409`（`SITE_MARKET_MISMATCH`、`SITE_CURRENCY_MISMATCH`、`SITE_LANGUAGE_MISMATCH`），不创建运行；语言比较沿用主语言标签口径。
- **运行快照与结果一致**。`execution.build_task` 新增 `market`／`locale` 参数，默认取规则 `site`，写入 `Task.market`、`task.input["market"]`／`task.input["locale"]`；工作台普通启动、接入自动采集与反馈复跑在 `Task.market`、`task.input` 和 `request_json` 中冻结同一市场与语言。`runtime/runner.py` 的 `_task_result` 与 `runtime/worker.py` 的 `_publish_stopped_task` 统一通过 `run_target_values` 取快照，缺失时回退规则 `site`；`runner.py` 的 `language_check` 预期语言同样优先快照语言。工作台运行摘要、任务详情运行项、最近运行与运行配置响应提供 `market`／`locale`。
- **文档**。更新 [09](../09-任务状态与计数契约.md)、[19](../19-采集规则与任务运行时.md)、[33](../33-用户工作流与前端信息架构.md) 与 [49](../49-任务树与最近任务工作台设计.md)，同步规格索引与交接页。未改动前端表单、规则 DSL、发现分页、执行器计数、导出选择、清理套餐、构建队列状态机或数据库结构。

| 项目 | 观察 | 判定 |
| --- | --- | --- |
| 基线定向回归 | 在分离工作树检出基线 `5233490` 并运行新增用例：`build` 6 项中 5 项失败或报错（任务编辑后构建按 DE 校验失败、规则 locale 不一致仍成功、缺少 `target_snapshot` 与有效目标解析）；`api` 6 项全部失败或报错（预览未解析有效目标，语言不匹配仍可启动、激活与复跑）；`runtime` 7 项中 4 项失败或报错（`build_task` 不记录 `input.market`／`locale` 快照，新运行无法传入目标覆盖）；缺快照历史回退用例在基线已通过 | 已复现 |
| 定向回归 | 同一批新增用例在当前实现全部通过，覆盖目标解析、构建快照冻结与自动采集跳过、规则 locale／currency 拒绝、目标缺失记录、启动预览有效目标、启动／激活／复跑语言或币种拒绝、主语言匹配与运行快照、完成／语言不匹配／规则变更提前停止／历史缺快照回退与取消结果 | 通过 |
| 后端 `build` 分组 | 234 项通过，耗时 29.636 秒 | 通过 |
| 后端 `runtime` 分组 | 184 项通过，耗时 40.599 秒 | 通过 |
| 后端 `api` 分组 | 539 项通过，耗时 79.417 秒 | 通过 |
| 静态检查 | `ruff check app` 通过 | 通过 |
| 前端验证 | `npm run verify`：eslint、typecheck、`design:check`、Vitest 125 文件 874 项、Prettier 格式检查与构建通过；未改前端文件，既有表单与启动预览保持兼容 | 通过 |
| 文档检查 | 链接、示例与导出复核通过；本 spec 与索引链接可解析 | 通过 |
| 8765 常驻入口 | `python scripts/serve_dev.py restart` 后 status 与工作区一致；`GET /workbench` 返回 200；SkatePro España 任务定义仅填国家 `ES`，启动预览返回 `effective_target` 市场 `ES`、语言 `es-ES`、币种 `EUR`（`country_default`／`market_default`）且保留既有 `PROXY_UNHEALTHY` 阻断，任务详情运行项返回 `market=ES`、`locale=es-ES`；tissus.net 未填目标字段时返回 `market_by_site=true`／`locale_by_site=true`；日志无异常。未启动真实运行或调用模型 | 通过 |
| 范围边界 | 无数据库结构迁移或历史重写；旧任务、旧构建、旧运行与旧结果仍可读取；未调用真实模型或站点 | 符合 AC-06 |

### 边界与回退

旧构建记录没有 `target_snapshot` 时继续按原查找顺序读取当前任务定义或请求目标，并在读取时解析有效目标；旧运行缺少 `task.input.locale` 或 `Task.market` 时，结果与 `language_check` 回退规则 `site` 值，不改写历史。多语言市场与未登记国家在任务只填国家时不会猜测语言，构建由规则声明并经主机验证记录。回退撤回目标解析、构建／运行快照与校验改动即可，旧记录按回退兼容读取，无历史数据变化。验收前状态为 `implemented`。
