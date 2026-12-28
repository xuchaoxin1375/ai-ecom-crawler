---
title: 通用人工采集 P0：通用详情页字段蓝图、草稿试跑与候选版本
spec_id: SPEC-127
document_type: spec
status: archived
owner: OpenCode
design: ../127-人工采集规则编辑器设计.md
visual_review: experiments/ui-manual-rule-editor/（旧 v2 原型，已被 2026-12-22 重新设计取代）
updated: 2026-12-22
---

# SPEC-127：通用人工采集 P0（通用详情页 + 自定义字段）

> **状态（2026-12-22，archived）**：本切片已由 [SPEC-127B](SPEC-127B.md) 取代。通用人工采集重新设计为“列表行 → 直接翻页 → 试跑 → 候选版本 → 运行导出”，见[设计文档](../127-人工采集规则编辑器设计.md)与 [ADR 0049](../adr/0049-通用人工采集采用行规则与静态样本选取.md)。下文与验证记录仅作历史保留：T-01／T-02 的草稿表、开关与 revision 思路沿用，详情页字段蓝图、`manual-v0` 与 v2 原型不再作为现行范围；T-03～T-06 未开工取消。

## 用户结果

操作者可以在某个任务下打开“通用采集编辑”，默认用空白自定义预设，在一个详情页样本上定义 5～10 个自定义字段（来源链、基础处理、类型、必填、输出列名），逐字段试跑看到命中与样本值，从元素清单点选写入选择器，最后把草稿保存为候选规则版本；候选版本走现有激活门禁，激活后正式运行按自定义列导出 CSV／JSON。整个过程不改变现有电商任务的商品 9 列规则、运行和导出路径。

## 范围与非目标

范围（P0）：

- `manual-v0` 实验 schema：单记录详情页、用户字段、中间字段（仅定义与试跑预览）、来源 fallback、基础 transforms、类型校验、自定义输出映射（CSV／JSON）。
- 草稿（独立存储、revision 乐观锁）→ 样本试跑（只读、无任务副作用）→ 保存候选版本（复用规则版本账本）→ 激活与运行（按 schema 分流，商品路径不走 `validate_product`，通用规则不被商品校验污染）。
- 生产前端按 v2 原型布局落地结构化编辑器（字段蓝图／字段编辑／字段值／验证），并以元素清单点选代替手写选择器作为辅助路径。

非目标（明确后置，不在本切片顺手做）：

- 列表页／多记录、记录展开（先取详情链接再逐页采）、内容分页与关联多页。
- 页面可视点选（渲染快照上点选高亮）——P0 用元素清单点选；可视快照另切片（需快照净化与坐标映射设计）。
- 字段引用／组合（`field_ref`、compose 跨字段）、`regex_extract`／`between` 新算子（P2）。
- 记录级 Python 后处理、HTTP 请求、AI 提取、随机插入等实验性能力（P4）；P0 遇到即拒绝，不提供开关。
- 文章／商品预设的生产实现：P0 只支持自定义预设的字段蓝图；商品 9 列继续走现有链路，文章字段集就是“自定义 + 若干字段”的用法，不设专门模板代码。

## 机制

```mermaid
sequenceDiagram
  participant E as 编辑器（前端）
  participant D as 草稿 API
  participant T as 试跑 API
  participant X as executor 提取原语
  participant L as 规则版本账本
  E->>D: PUT document（revision 乐观锁）
  E->>T: POST test {url, engine}
  T->>X: 按来源链提取 + transforms + 类型校验
  X-->>T: 逐字段值/命中来源/警告 + 元素清单
  T-->>E: 结果（不写任务/结果/CSV）
  E->>D: POST publish {note}
  D->>L: create_rule_version（source=manual，candidate）
  Note over L: 激活仍走现有门禁；manual schema 不走 validate_product
  L->>X: 正式运行按 manual-v0 分流生成通用记录并导出
```

关键决策：

- **独立 schema 与分流点**：`schema_version: "manual-v0"`、`kind: "manual-experiment"`，与现有商品 schema 并存；分流只发生在规则加载／执行入口按 schema 版本判断，商品路径代码不改语义。
- **试跑与正式运行共用一条提取实现**：试跑 API 直接调用正式运行的字段构建函数，禁止另写“预览版提取器”；预览差异只能来自样本页差异。
- **草稿独立表**：草稿不是规则版本，单独 `manual_drafts` 表保存结构化 document、`base_version` 与 `revision`；发布才经 `store.create_rule_version` 生成候选（`source_build_id` 为空、来源记为 manual 的方式由 T-02 按账本现有字段落位并在实现记录中写明）。
- **实验线开关**：系统设置 `manual_collector_enabled` 默认关闭；关闭时前端入口不可见、草稿／试跑／发布 API 返回 404。打开不改变任何现有链路。

## AC

| 编号 | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 开关关闭时任务详情无“通用采集编辑”入口，草稿／试跑／发布 API 返回 404；开启后入口可见。开关本身不需重启（沿用现有设置即时生效机制） |
| AC-02 | MUST | 草稿可创建（绑定任务节点与基线版本）、读取、整表更新、删除；更新带 `revision`，冲突返回 409 并带当前 revision，服务端不覆盖他人改动；草稿不出现在规则版本列表、不影响当前生效规则 |
| AC-03 | MUST | schema 校验在服务端执行：字段键名非法（输出 `^[a-z][a-z0-9_]*$`、中间字段 `^_[a-z][a-z0-9_]*$`）、输出列名重复、中间字段标 必填／输出、未知来源类型、未知算子、实验性算子（Python／HTTP／AI／随机）出现 → 422 且问题列表带字段键；字段数 ≤50、中间字段 ≤20、来源数 ≤10/字段、选择器与参数长度有上限（具体值实现时定并写测试） |
| AC-04 | MUST | 试跑只作用于已保存草稿的 document 与一个样本 URL：返回逐字段样本值、命中来源下标、状态（命中／警告／未命中）、HTTP 状态与耗时、引擎；不写任务、不写运行结果、不写 CSV、不保存整页 HTML；样本 URL 不在任务站点允许来源（域名）内时拒绝并说明；抓取失败／超时／挑战返回结构化原因码，不返回空成功 |
| AC-05 | MUST | 试跑与元素清单：响应含上限 200 条元素（标签、截断文本、生成选择器、是否被某来源命中），生成选择器不唯一时在清单中如实呈现而不假装精确；清单不含整页 HTML、Cookie 或凭据 |
| AC-06 | MUST | 发布候选：结构阻断（validate 不过、来源为空、必填字段在最近试跑中未命中且未被显式确认）拒绝并列出问题字段；仅警告（可选字段未命中、类型不符、多值分隔符未确认）允许发布，警告写入版本说明／审计信息；成功生成 `candidate` 规则版本并返回版本号，不直接激活；重复发布同一 revision 内容不产生重复版本由实现说明（按 sha 去重或新版本号，二选一并写测试） |
| AC-07 | MUST | manual 候选可经现有激活门禁激活到其任务（不走商品 `validate_product`），正式运行对目标详情页生成通用记录（字段键 → 输出列名映射生效）；商品规则的激活与运行结果与基线一致（现有 runtime 测试全过即为证据，不另写商品对照运行） |
| AC-08 | MUST | 输出：CSV 按输出列顺序与列名导出，多值以 `；` 连接（document 可配 `multiple_separator`，默认值写死为 `；` 并在界面提示）；JSON 为对象数组、键为输出列名、多值字段为数组；空值 CSV 为空单元格、JSON 为 `null`；类型不符（number／date／url 解析失败）时该字段值置空并在试跑与运行摘要中记 `TYPE_MISMATCH` 警告，不整条丢弃 |
| AC-09 | MUST | 前端落地 v2 结构：字段蓝图（输出／中间分组、状态、计数）、字段头可编辑（名／键／类型／必填／多值／是否输出／输出列名）、来源链与处理链可编辑可测试、字段值页签、验证页签问题可定位字段；主操作只有一个“保存候选版本”；离页未保存提示与 PUT revision 冲突提示齐备 |
| AC-10 | MUST | 前端滚动可达：1280 主规格下字段列表、字段编辑、验证列表各自的末尾控件可滚达（沿用原型探针思路在生产页人工走查或脚本断言），390 窄屏无页面级横向溢出且主路径（选字段→测试→保存）可达；禁止以首屏截图代替滚动走查 |
| AC-11 | MUST | 安全与边界：试跑复用现有出口选择与 SSRF 防护（`net_guard`），不接受任意内网地址；请求超时、响应大小、并发试跑上限沿用现有抓取预算；选择器与正则参数不执行任意代码（P0 无 regex 来源类型亦无脚本算子）；日志不记录整页 HTML 与凭据 |
| AC-12 | MUST | 测试与门禁：新增后端测试覆盖 schema 校验、草稿 revision 冲突、试跑无副作用、元素清单上限、发布阻断/警告、manual 运行与两种输出格式；受影响分组（`api`、`runtime`、`rule` 相关以实现时分组为准）通过，`ruff check app` 与 OpenAPI 快照更新通过；前端 `lint`／`typecheck`／`design:check`／`test`／`format:check`／`build` 通过；8765 实际入口走查通过并记录（临时端口证据不算完成） |

## 接口与行为

### `manual-v0` document（结构化 JSON 提交，服务端 canonical 序列化为 YAML 存版本）

```yaml
schema_version: "manual-v0"
kind: "manual-experiment"
rule_id: "manual-<task-node-hash>"   # 由服务端按任务节点生成，用户不填
preset: "custom"
record:
  mode: "detail"
  target_pattern: "^/journal/[a-z0-9-]+$"
fields:
  title:
    label: "标题"
    type: "text"          # text | number | date | url | html | list
    required: true
    multiple: false
    output: "title"
    sources:
      - {type: "css_text", selector: "h1.entry-title"}
      - {type: "xpath_text", selector: "//h1[contains(@class,'entry-title')]"}
    transforms:
      - {op: "trim"}
      - {op: "strip_suffix", value: " | Atelier Nord"}
helpers:
  _section:
    label: "栏目"
    type: "text"
    sources: [{type: "css_text", selector: ".crumb .current"}]
    transforms: [{op: "trim"}]
output:
  format: "csv"           # csv | json
  multiple_separator: "；"
```

- 来源类型只允许现有提取原语映射：`css_text`／`css_attr`／`css_html`、`xpath_text`／`xpath_attr`／`xpath_html`、`json_ld`（字段路径）、`title`、`canonical`、`breadcrumb`、`constant`；实现时按 `executor/extract.py` 的真实类型名对齐，文档中的名字只是本文命名。
- transforms 只允许现有基础集：`trim`、`collapse_whitespace`、`strip_prefix`、`strip_suffix`、`prefix`、`suffix`、`replace_literals`、`regex_replace`、`accept_if`、`reject_if`、`max_length`，以及编解码组 `html_encode`、`html_decode`（别名 `decode_entities`）、`url_encode`、`url_decode`、`unicode_encode`、`unicode_decode`、`js_string_encode`、`js_string_decode`、`base64_encode`、`base64_decode`（语义见 [60](../60-字段级后处理与组合设计.md#算子)）。其余算子 422。（2026-12-09 纠正：此前误列 `html_to_text`／`clean_description`，二者是 `normalize`/`extract` 内部函数、不是 transforms 算子。）
- 中间字段无 `required` 与 `output`；P0 中间字段只参与试跑预览（在字段值中以中间值区展示），不被引用、不进输出。

### 草稿与试跑 API

| 接口 | 行为 |
| --- | --- |
| `POST /api/tasks/{node_id}/manual-drafts` | 以任务当前规则版本为基线创建空 document（预设 custom、单记录）；返回 201 与 `revision: 1` |
| `GET /api/manual-drafts/{draft_id}` | 返回 document、`revision`、`base_version`、更新时间 |
| `PUT /api/manual-drafts/{draft_id}` | body 含 `document` 与期望 `revision`；通过 schema 校验后整表替换并 `revision+1`；冲突 409 带当前 revision |
| `DELETE /api/manual-drafts/{draft_id}` | 删除草稿；已发布候选不受影响 |
| `POST /api/manual-drafts/{draft_id}/test` | body `{url, engine}`；只读试跑，返回 AC-04／AC-05 的结构与最近一次试跑摘要（供发布阻断判断） |
| `POST /api/manual-drafts/{draft_id}/publish` | body `{note}`；按 AC-06 生成候选版本并返回 `{rule_version, sha256, warnings[]}` |

前端入口：任务详情「规则」页签在开关开启时显示“通用采集编辑”；编辑页路由按现有路径式路由新增懒加载页（路径由实现按路由表落位并在任务记录中写明）。

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 schema 与通用校验 | OpenCode | 新增 `app/src/ecom_crawler/manual/__init__.py`、`schema.py`（document 模型与校验）、`app/tests/test_manual_schema.py`；`executor/transforms.py` 新增 `max_length` 算子及 `app/tests/test_transforms.py` 用例 | 现有商品 schema、`validate_product`、其余执行器语义（`max_length` 为纯增量算子，拒绝超长候选） | 无 | AC-03、AC-08（类型口径） | `test_manual_schema` 18 项、`test_transforms` 16 项、ruff | 两测试文件通过；`run.py all -k transform/manual` 通过 | IMPLEMENTED |
| T-02 草稿存储与 API | OpenCode | `app/src/ecom_crawler/manual/service.py`、`runtime/store.py`（`manual_drafts` 表与存取方法，增量建表）、`web/app.py` 路由段、设置项 `manual_collector_enabled`、`app/schemas/openapi.json`、`app/tests/test_manual_drafts.py` | 规则版本账本语义、现有规则接口、迁移旧数据 | T-01 | AC-01、AC-02、AC-06（发布段；试跑阻断待 T-03 并入同一问题列表） | `test_manual_drafts` 10 项、后端 `api` 分组 451 项、ruff、OpenAPI 快照已重新生成 | 同左（见验证记录） | IMPLEMENTED |
| T-03 试跑与元素清单 | 待认领 | `app/src/ecom_crawler/manual/testing.py`（或并入 service）、`executor/extract.py` 与 `executor/transforms.py` 的只读复用点（仅新增薄封装，不改现有行为）、相关测试 | 正式运行管线、抓取预算与出口策略语义、任务写入路径 | T-01、T-02；探针已完成，生产实现吸收其两项 FINDING（json_ld 块语义、匹配计数） | AC-04、AC-05、AC-11 | 新测试断言无任务/结果写入、超限与越界来源拒绝 | 探针 `experiments/manual-engine-probes/probe_t03_extract_elements.py`：19 项 ok（含 2 项 FINDING），manual 规格与 `extract_field` 一对一兼容、选择器生成 5/5 唯一、子树即页面可行 | PLANNED |
| T-04 运行时分流与输出 | 待认领 | 新增 `executor/manual_record.py`（字段构建与输出渲染）、`executor/runner.py` 或 `runtime/rule.py` 的 schema 分流点（以实现时定位为准，只加分支不改商品分支）、相关测试 | 商品提取／规范化／CSV 路径、发现与调度语义 | T-01；探针已确认存储层可容纳通用记录、商品形状假设集中在两个 runner（见验证记录），实现仍需逐项核对数据页／导出入口 | AC-07、AC-08 | `runtime` 分组、manual 运行与输出用例、ruff | 探针 `experiments/manual-engine-probes/probe_t04_storage.py`：6 项 ok（含 3 项 FINDING），`result_json` TEXT 往返成功、`create_rule_version` + `notes` 现成可用 | PLANNED |
| T-05 前端编辑器 | 待认领 | 新增 `app/frontend/src/features/manual/`（页面与组件）、`app/frontend/src/lib/api.ts` 类型与调用、路由表入口、任务详情规则页签入口、设置开关 UI、对应测试 | 共享组件契约（复用 `components/ui`，不手写第二套表格/选择器）、任务树与构建页行为 | T-02、T-03 契约冻结后联调 | AC-09、AC-10 | 前端 `verify`；8765 实际入口走查（1280 与 390，含滚动走查） | 测试与走查记录（截图放仓库外证据目录） | PLANNED |
| T-06 文档与索引 | 协调者 | 本 spec、`docs/127`、本页索引（`docs/specs/README.md`）、`docs/README.md` 的 127 行补充 | `docs/15-交接.md` 按协调者节奏更新，不与并行切片互相覆盖 | T-01～T-05 实现记录 | 链接与导出校验 | `check_docs_links.py --require-tracked`、导出复核 | 同左 | PLANNED |

## 验证记录

实际执行（2026-12-09，T-01 + T-03/T-04 探针）：

- T-01：`tests.test_manual_schema` 18 项、`tests.test_transforms` 16 项（含新增 `max_length` 3 项）通过；`tests/run.py all -k transform`（21 项）与 `-k manual`（25 项）通过，新测试文件能被 `all` 全量发现；ruff 对 `manual/`、`transforms.py` 与新测试无报错。
- T-03 探针：`probe_t03_extract_elements.py` 19 项 ok、0 失败，含 2 项 FINDING——`json_ld` 只解析 Product/ProductGroup 块（Article 块返回空，T-03 须定通用块解析或明示限制），整页多匹配静默取第一条（试跑 API 必须返回匹配计数并在验证中告警）。选择器生成 5/5 唯一、子树即页面提取成立。
- T-04 探针：`probe_t04_storage.py` 6 项 ok、0 失败，含 3 项 FINDING——商品形状引用集中在 `executor/runner.py`（ExtractedProduct 3、validate_product 2）与 `runtime/runner.py`（validate_product 4）；`task_items.result_json` 为 TEXT 且通用记录 JSON 往返成功；`create_rule_version` 与 `RuleVersion.notes` 可直接承载 manual 候选，无需改账本结构。结论全文见 `experiments/manual-engine-probes/README.md`。
- T-02：`tests.test_manual_drafts` 10 项通过（开关默认 404、创建绑定服务端 rule_id 与基线版本、revision 冲突 409、校验 422 带问题路径、发布阻断/成功/同内容去重/改版次版本、删除、只读 403）；后端 `api` 分组 451 项通过；全仓 ruff 通过；OpenAPI 快照已重新生成（仅新增 manual 路由段）。发布时的试跑阻断（必填未命中）依赖 T-03，当前以发布级 schema 完整性为阻断口径，警告列表暂为空，T-03 落地时并入同一响应结构。
- 编解码算子包（2026-12-09，T-01 后增量）：transforms 新增 `html_encode`/`html_decode`（别名 `decode_entities`）、`url_encode`/`url_decode`（`encoding`／`safe`／`plus_as_space` 参数，加载时校验 codec）、`unicode_encode`/`unicode_decode`、`js_string_encode`/`js_string_decode`、`base64_encode`/`base64_decode`（非法载荷拒绝候选不抛错）；`tests.test_transforms` 增至 26 项全部通过，含 GBK 百分号解码、代理对往返与提取链集成用例。manual schema 经既有 `validate_transforms` 自动接纳该组算子（仅此组，不放开实验算子）。
- 未执行：T-05 未实现，无前端与 8765 走查证据；本节覆盖 T-01、T-02 与两项探针，不得据此把 spec 写成 `verified`。后续任务按 AC 回填；触及用户入口的完成结论必须用 8765 实际走查。

## 未覆盖与已知边界

- `json_ld` 来源在 P0 只解析 Product/ProductGroup 块（探针证实 Article 块返回空）；通用 JSON-LD 块解析是 T-03 的显式决策项，未决前该来源在界面上不得暗示可取任意块。
- 整页多匹配位置默认静默取第一条（现有 extractor 语义）；试跑必须返回匹配计数，非多值字段多匹配在验证中告警，正式运行保持同一语义并在运行摘要中可见。
- 试跑样本为单页；多样本命中率与批量验证在 P0 后以批次试跑补，不在草稿里假装代表全站。
- 元素清单的选择器由启发式生成，可能漂移或不唯一；清单只作辅助，正式来源以字段编辑器中的选择器文本为准并经试跑确认。
- 中间字段在 P0 无引用消费点，价值仅为排错预览；P2 引入字段引用后需补环检测 ADR。
- manual 规则的删除、批量清理、运行分析等任务详情周边功能是否完整覆盖通用记录，需在 T-04 联调时逐项核对，缺口按新切片登记，不在本切片扩scope。
- 未在真实站点执行 manual 正式运行；验收走查用本地 fixture 站点（合成页面），真实站点试跑需另行按采集预算授权。

## 停止条件

- 发现运行结果存储或任务状态机写死商品记录形状，通用记录无法以增量分支接入：停下，报告影响面，先立 ADR 再动公共管线。
- 需要新增数据库迁移框架或修改既有表结构（只允许新增 `manual_drafts` 表）：停下报告。
- 发现现有激活门禁与 manual 候选在同一账本内无法共存（版本唯一性、状态机假定商品 schema）：停下，先定兼容方案。
- 范围膨胀到列表模式、脚本算子或可视快照：停下，拆新 spec。
- 同一失败重复出现两次未定位根因：停下报告，不叠加修复。

## 回滚

- 关闭 `manual_collector_enabled` 即隐藏入口并使 API 返回 404；已存草稿与已发布候选保留在账本中（不删除），重新开启后可继续使用。
- 已激活的 manual 规则在关闭开关后不自动切换任务当前规则，操作者走现有规则切换流程回退到商品版本；核对点写入 T-04 实现记录。
- 代码回滚为单提交回退本切片新增文件与分支点；商品路径除分流判断外不应有行为变更，回滚后以现有 runtime 测试复核。
