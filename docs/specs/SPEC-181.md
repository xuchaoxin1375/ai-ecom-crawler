---
title: 商品卡片与表格行取数、报价绑定与详情补全
spec_id: SPEC-181
document_type: spec
status: verified
owner: OpenCode
design: ../19-采集规则与任务运行时.md
updated: 2026-12-21
visual_review: 2026-12-21 规则试跑弹窗列表行视图：1280x900 与 390x844 逐张查看证据截图，商品页字段保持不变，列表行默认隐藏取值、切换显示取值、行状态与候选来源清晰，390 卡片无横向溢出，控制台 0 项目错误；证据在仓库外 workbench/spec-181-ui-20261221/
---

# SPEC-181 商品卡片与表格行取数、报价绑定与详情补全

商品列表页的商品卡片和表格行通常把链接、编号、名称、主图和可核实的报价放在同一行内，但详情页可能缺少某字段或只提供动态价格。本切片让声明式规则在 listing 来源上按行切分并做行内相对提取，把有效行作为携带候选数据的商品工作项交给详情页补全；沿用既有有序回退、报价币种绑定、URL 去重、试跑诊断和商品标准校验，不改变旧规则结果。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 行内提取器、候选与详情合并 | OpenCode | VERIFIED | `app/src/ecom_crawler/executor/extract.py`、`app/src/ecom_crawler/executor/manifest.py`、`app/tests/test_extractors.py` |
| T2 规则契约、schema 1.8 与预检 | OpenCode | VERIFIED | `app/src/ecom_crawler/runtime/rule.py`、`docs/schema/manifest.schema.json`、`app/tests/test_rule_preflight.py` |
| T3 运行时列表行候选与详情补全 | OpenCode | VERIFIED | `app/src/ecom_crawler/runtime/runner.py`、`app/tests/test_execution.py` |
| T4 试跑诊断、CLI、工作台 API 与前端视图 | OpenCode | VERIFIED | `app/src/ecom_crawler/rule_trial.py`、`app/src/ecom_crawler/cli.py`、`app/src/ecom_crawler/web/schemas.py`、`app/src/ecom_crawler/web/tasks_api.py`、`app/frontend/src/lib/apiTypes.ts`、`app/frontend/src/lib/apiSystem.ts`、`app/frontend/src/features/preview/RuleTrialDialog.tsx`、`app/frontend/src/features/preview/PagePreviewWindow.test.tsx`、`app/tests/test_cli.py`、`app/tests/test_page_preview.py`、`app/schemas/openapi.json` |
| T5 文档、构建契约与能力卡 | OpenCode | VERIFIED | `app/src/ecom_crawler/builds.py`、`docs/19-采集规则与任务运行时.md`、`docs/08-采集方案与兼容契约.md`、`docs/22-网址发现与分页策略.md`、`docs/engine/engine-capabilities.md`、本页及索引与交接页 |

本切片只扩展声明式商品规则的 listing 行内候选提取与详情补全。仅凭行数据直接产出商品（不抓取详情页）、adapter／sitemap／public_json 的行取数、新的 transforms、多值字段、行编号写入内部商品记录或 9 列 CSV、真实站点验证均不在范围内。旧 schema 规则和现有提取器行为保持不变。

## 设计说明与机制图

规则使用 `schema_version: "1.8"`，在 `discovery.sources[].type=listing` 下增加可选的 `row` 配置：`selector`（行边界，CSS 字符串或 `{xpath: "..."}`）、可选的 `id`（行编号 fallback 规格）和必填的 `fields`（行内字段，只允许 `name`、`price.amount`、`price.currency`、`primary_image_url`）。声明 `row` 时，该 listing 来源的 `product_link_selector`（或 `discovery.link_selector` 回退）在每行内取链接；行内字段、行内链接和可选 `id` 使用相同的 fallback／transform 链。行内提取器只允许 `css_text`、`css_attr`、`css_html`、`xpath_text`、`xpath_attr`、`xpath_html`、`constant`、`price_pair`；行内 XPath 必须相对（以 `.` 开头），避免跨行串值。

每个匹配行按行上下文独立提取：先解析行内链接并按现有来源、路径、范围、商品 URL 模式和归一化 URL 过滤；重复链接行不新增候选。随后在行内提取 `id` 和字段回退，价格金额与币种必须在同一行内同时取得、金额为正有限数且币种为三字母代码，才作为完整行报价候选；不完整或不可核实的报价不使用。字段值沿用名称清洗、相对图片地址补全和 transforms；每个有效行生成携带候选值的商品工作项，完整候选随工作项结果保存。详情页抓取和正式提取流程不变；详情字段优先，缺失的 `name`、`primary_image_url` 使用行候补，详情报价不完整时整对使用行报价，不跨来源拼接金额和币种。合并后仍由原 `validate_product` 和接纳流程判断有效、排除或失败，字段来源标记行候补来源。

```mermaid
flowchart TD
  L["列表页 HTML"] --> R["row.selector 切行"]
  R --> K["行内链接解析与范围过滤"]
  K -->|缺链接、范围外或重复| S["记录跳过原因，不新增候选"]
  K -->|有效链接| X["行内 id 与字段回退<br/>相对选择器、transforms、报价成对"]
  X --> D["保存行候选到商品工作项<br/>按规范化 URL 去重"]
  D --> P["抓取商品详情页并正式提取"]
  P --> M["详情字段优先<br/>缺失核心字段用行候补，报价整对回退"]
  M --> V["原商品标准校验<br/>接纳／排除／失败"]
  X -. "rule-test --scope rows" .-> T["试跑诊断：行数、状态与逐字段候选"]
```

试跑复用 `FieldDiagnostics`：`rule-test --scope rows` 和工作台规则试跑的「列表行」视图在样本页上切行，报告匹配行数、候选／跳过状态和逐行逐字段候选（来源、命中数、采用状态与报价信息），默认隐藏样本值，`--show-values` 才显示经过截断和 URL 脱敏的预览。报告有界并标记截断；`--scope` 默认为现有商品页字段，旧入口输出不变。

## 验收条件

- **AC-01 行内相对提取与边界（MUST）**：`schema_version: "1.8"` 的 listing `row` 支持 `selector`、可选 `id` 与允许字段；每行字段和链接只在该行元素内求值，相邻行缺字段、字段顺序变化或使用不同表格列时，编号、链接与报价仍对应同一行，不跨行串值。行内 XPath 非相对、未知字段、页面级提取器、preset 或非法选择器在加载或预检时给出明确错误。
- **AC-02 候选、去重与报价绑定（MUST）**：每行最多产生一个商品候选；缺链接、链接超出范围、重复链接行不新增候选，重复行不扩大候选或有效商品集合。行内报价只有金额与币种在同一行同时取得且为有效正价与三字母币种时才成为候选；缺字段继续由既有回退与详情补全处理。
- **AC-03 详情补全与标准校验（MUST）**：行候选随商品工作项进入详情页流程，详情页仍正常抓取与提取；详情字段优先，缺失的 `name`、`primary_image_url` 和完整报价由行候补补齐，报价不跨来源拼接；最终按原商品标准校验并保留行候选编号与字段来源追溯。仅凭行数据不直接产出商品；详情抓取失败仍按原流程失败。
- **AC-04 规则契约与兼容（MUST）**：`schema_version: "1.8"` 接受 `row` 并继续允许 1.4–1.7 能力；1.7 及更早版本拒绝 `row`；`docs/schema/manifest.schema.json`、构建契约、引擎能力卡与运行时加载器一致；旧 schema 规则验证、提取和运行结果不变。
- **AC-05 试跑诊断与界面（MUST）**：CLI `rule-test --scope rows` 与工作台规则试跑「列表行」视图报告行数、行状态和逐字段候选诊断，默认省略样本值，`--show-values` 展示脱敏预览，不访问网络、不写任务或结果；前端受影响测试、lint、类型检查、设计契约、格式检查与构建通过；后端规则、运行时、CLI／API 与 `ruff` 通过，文档链接与导出复核通过。

## 验证方式与证据

使用本地合成列表卡片、表格行和对应详情页 fixture 覆盖行边界、缺字段、字段顺序变化、重复行、范围外链接、行内报价绑定与不完整报价、详情补全优先级、报价整对回退、最终校验和分页续页。规则加载与 preflight 覆盖 schema 版本、字段与提取器限制、相对 XPath 和选择器编译。试跑检查使用 CLI 与工作台 API 的临时目录／归档，断言无网络调用、无账本写入和默认报告不含样本值。文档改动后运行链接、示例与导出检查。真实站点验证不在本切片自动范围内。

## 验证记录

2026-12-21，Windows、Python 3.13.13，基线 `96f2308`，使用本地合成 HTML、临时规则、临时目录和本地代理夹具；未访问真实站点或调用模型。

实现落点：

- **提取器与合并**。`executor/extract.py` 新增行作用域选择、行内链接解析与范围过滤、行内字段回退与 transforms、行编号候选、仅保留同行的有效完整报价、重复链接跳过和 `apply_row_candidate` 详情补全；`executor/manifest.py` 增加行字段校验，限制行内提取器、禁止 preset、要求行内 XPath 以 `.` 开头。
- **规则契约**。`runtime/rule.py` 与 `manifest.schema.json` 增加 `schema_version: "1.8"` 和 listing `row`，1.8 继续允许 1.4–1.7 能力；1.7 及更早版本拒绝 `row`，非 listing 来源拒绝 `row`；行选择器、链接选择器、字段、`id` 和选择器在加载或预检时校验。
- **运行时**。`runtime/runner.py` 在列表页按行产出携带 `row_candidate` 的商品工作项并随分页延续行配置；规范化链接去重，重复链接不新增工作项；商品页正常抓取与提取后由行候选补齐缺失核心字段，报价整对回退，来源标记 `row:<label>`，最终仍走原 `validate_product`，工作项结果保留行序号、行编号和已用字段。
- **试跑与界面**。`rule_trial.py` 与 CLI 增加 `--scope rows`（默认 `product` 不变），工作台 `rule-test` 支持 `scope`；前端规则试跑弹窗增加「商品页字段／列表行」切换和行诊断表；默认省略样本值，`--show-values` 才显示脱敏截断预览。更新 OpenAPI 快照、构建契约与引擎能力卡。

| 范围 | 实测结果 |
| --- | --- |
| 规则组 | `rules` 174 项通过：行内相对提取、相邻行缺字段与顺序变化、重复／缺链接／范围外链接、行内报价完整性与无效值、XPath 相对与 transforms、详情补全优先级与报价整对回退、schema 1.8 接受与 1.7 拒绝、非法行字段／提取器／preset／绝对 XPath／非 listing row、JSON Schema 与预检选择器路径 |
| 运行时组 | `runtime` 192 项通过：3 个端到端夹具覆盖行候选补全、缺字段回退、重复行与分页延续、详情抓取失败和最终标准校验拒绝；CLI 行试跑默认隐藏值、`--show-values` 脱敏与缺少行配置错误 |
| 构建组 | `build` 234 项通过；规则契约提示与既有构建流程回归通过 |
| API 组 | `api` 541 项通过；新增归档列表行试跑、`show_values` 预览、只读不写账本、无行配置返回 422，以及 `test_page_preview` 30 项回归 |
| 其他后端 | `tests.test_schema` 5 项通过；`ruff check app` 通过 |
| 前端验证 | `npm run verify` 通过：lint、typecheck、design:check、Vitest 125 文件 876 项、Prettier 格式检查与生产构建 |
| 文档检查 | `python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、导出与 ZIP 复核通过；本 spec 在运行 `--require-tracked` 前纳入 git |
| 常驻入口 | 8765 已重启/加载最新构建，状态与当前工作区代码一致，`GET /workbench` 与 `GET /api/system` 返回 200；`GET /workbench` 返回新构建 `assets/index-CXqPqTfe.js`。`check_ui_geometry.py --path /workbench` 在 1280x900 通过（`overflow=0px`、`tables=1`、无控制台错误）。现有账本任务没有原页归档，因此规则试跑弹窗的列表行真实后端走查在隔离临时实例 `8899` 上用本地合成归档完成并已停止 |
| 范围边界 | 仅新增声明式 listing 行候选提取与详情补全；未实现仅凭行数据直接产出商品、adapter／sitemap／public_json 行取数、新 transforms、行编号进入商品记录或 9 列 CSV、真实站点验证；旧 schema 规则结果不变 | 符合 AC-04 |

### 视觉走查

- 视口：1280x900 桌面；390x844 移动卡片模式。
- 截图与报告：仓库外 `C:\repos\ai-ecom-crawler-evidence\workbench\spec-181-ui-20261221\` 的 `02-product-trial.png`、`03-rows-trial-values.png`、`04-rows-trial-default.png`、`05-rows-trial-390.png`、`report.json`。
- 观察：商品页字段视图保留原状态和表格；切到列表行后显示「行提取通过」、行数／候选／重复／缺链接摘要及行状态、字段、候选来源、命中数、结果；默认不显示取值预览，点击「显示取值预览」显示名称、价格、币种、行编号等脱敏预览，再次隐藏；390 宽度切为卡片流（无表格，16 个 `<dl>` 字段项），弹窗宽 366，页面无横向溢出；1280 弹窗宽 860，页面滚动宽 1265≤1280，表格在共享滚动容器内；控制台 0 项目错误、0 页面异常。
- 状态：桌面产品页视图 `PASS`；范围切换与 Tabs `PASS`；列表行默认与显示取值 `PASS`；390 卡片收纳 `PASS`；共享 `DataTable` 表头与滚动 `PASS`；`/workbench` 几何检查 `PASS`；真实 8765 归档弹窗走查 `NOT_RUN`（现有任务无归档，改为隔离实例同功能真实后端走查）；真实站点验证 `NOT_RUN`（不在本切片范围）。

### 边界与回退

行内链接、编号和字段只在匹配行元素内求值，行内 XPath 必须相对；声明 `row` 时链接不满足来源范围或 URL 模式的行走跳过统计，不新增候选。行报价只有金额与币种在同一行内同时有效时才成为候选，不跨行或跨来源拼接；详情页缺失字段用行候补，详情报价不完整时整对使用行报价。详情页仍须抓取成功并通过原商品校验；仅行数据不会直接接纳。回退按提交撤回行内提取、schema 1.8 校验、运行时合并、试跑视图和文档改动，旧规则与任务数据无需迁移。

2026-12-21 项目方收到验收范围、走查证据与上述验证结果后确认验收通过。

## 回退

按提交回退行内提取、schema 1.8 校验、运行时合并、试跑视图和文档改动。规则文件与既有任务数据无需迁移；旧 schema 规则不经过新增分支。
