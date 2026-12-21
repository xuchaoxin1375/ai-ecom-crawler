---
title: 指定脚本节点内嵌 JSON 取数与试跑诊断
spec_id: SPEC-180
document_type: spec
status: verified
owner: OpenCode
design: ../19-采集规则与任务运行时.md
updated: 2026-12-21
---

# SPEC-180 指定脚本节点内嵌 JSON 取数与试跑诊断

声明式商品规则的字段回退目前只能从 JSON-LD 主体（`json_ld`）或 DOM 提取字段。许多商品页把首屏商品数据放在 `__NEXT_DATA__`、`application/json` 或初始 state 脚本块中；这些载荷不是 JSON-LD，现有提取器无法读取。本切片让规则按声明选择指定脚本节点、读取其中的合法 JSON 并按路径取字段，复用现有有序回退、字段类型处理、报价绑定、输入大小限制和试跑诊断，不改变旧规则结果。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 内嵌 JSON 提取器与字段类型 | OpenCode | VERIFIED | `app/src/ecom_crawler/executor/extract.py`、`app/tests/test_extractors.py` |
| T2 规则契约、schema 版本与预检 | OpenCode | VERIFIED | `app/src/ecom_crawler/executor/manifest.py`、`app/src/ecom_crawler/runtime/rule.py`、`docs/schema/manifest.schema.json`、`app/tests/test_rule_preflight.py` |
| T3 试跑诊断与前端状态标签 | OpenCode | VERIFIED | `app/src/ecom_crawler/rule_trial.py`、`app/frontend/src/features/preview/RuleTrialDialog.tsx`、`app/frontend/src/features/preview/PagePreviewWindow.test.tsx`、`app/tests/test_cli.py` |
| T4 文档、构建契约与能力卡 | OpenCode | VERIFIED | `app/src/ecom_crawler/builds.py`、`docs/19-采集规则与任务运行时.md`、`docs/08-采集方案与兼容契约.md`、`docs/22-网址发现与分页策略.md`、`docs/engine/engine-capabilities.md`、本页及索引与交接页 |

本切片只扩展商品字段提取。JavaScript 赋值包装（如 `window.__STATE__ = {...}`）、执行页面脚本、公开 GET JSON 的通用商品字段映射、发现侧 `embedded_json` 来源、把列表字段拼成多值输出、任意 JSONPath 表达式和新的 transforms 均不在范围内。旧 schema 规则和现有提取器行为保持不变。

## 设计说明与机制图

规则使用 `schema_version: "1.7"` 和回退类型 `type: embedded_json`，在新字段内声明 `selector`（CSS 字符串或 `{xpath: "..."}`，只接受 `<script>` 元素）、可选 `index`（0 起始，默认 0，用于在多个匹配脚本块中按规则选择）与 `path`（与 `json_ld` 相同的点分路径：数字段按索引取列表项，省略索引按顺序遍历列表，路径终点列表按元素展开为有序候选）。`price.amount` 可继续使用 `take: first`（默认）、`first_positive`、`min_positive`。

提取器只解析所选脚本节点文本中的严格合法 JSON：空文本、非 `script` 节点、索引越界、畸形 JSON（含 `NaN`／`Infinity`）、超过 1 MiB 的 UTF-8 载荷和缺少路径分别给出可核对状态；畸形或超大载荷不会静默改读其他脚本块。解析结果按页面内脚本节点缓存，供多个字段复用。提取仍走现有 `_field_hits` 循环：任一候选缺失、类型不符或 transform 拒绝后继续下一条 fallback，诊断记录候选类型、命中数、采用状态和样本值开关。

字段类型沿用商品数据口径：文本字段接受字符串或数字标量；`description_html` 要求字符串并复用描述清洗与描述状态；URL 字段要求字符串并由现有流程补全相对地址；`price.currency` 要求字符串并复用币种归一化；`price.amount` 复用数字解析与正价限制。金额路径所在对象的最近祖先字典若带 `priceCurrency`、`currencyCode`、`currency_code` 或 `currency`，币种与所选报价绑定；配置了 `site.currency` 时过滤不匹配报价并约束 `price.currency`，未配置目标币种但出现多个报价币种时报告歧义，不跨币种比最低价。

```mermaid
flowchart TD
  A["字段 fallback: embedded_json"] --> B["selector 选脚本块<br/>index 按规则取值"]
  B -->|不是 script 或索引越界| X["记录对应状态并继续下一 fallback"]
  B --> C{"文本是严格合法 JSON<br/>且不超过 1 MiB？"}
  C -->|空、畸形或超大| X
  C -->|是| D["解析并按 path 展开候选值"]
  D -->|路径缺失| X
  D --> E{"按字段类型处理<br/>报价绑定与 take 选择"}
  E -->|类型不符或无有效值| X
  E -->|得到字段值| F["应用 transforms 与字段清洗"]
  F -->|被拒绝| X
  F -->|有效| G["采用字段并记录来源与诊断"]
```

试跑诊断复用 `FieldDiagnostics`：CLI 与工作台归档试跑都会列出每个候选的 `extractor`、 `matches`、`status` 和获选来源；价格报价路径继续通过 `quote_path` 展示，默认隐藏样本值。前端补充新状态的显示文案。

## 验收条件

- **AC-01 合法载荷与有序回退（MUST）**：规则能按点分路径读取脚本节点内合法 JSON 的标量值，也能在路径终点或遍历中处理列表并保持顺序；`take` 对价格列表按声明选择。缺失路径、类型不符等失败候选继续下一条 fallback；启用诊断前后商品字段、来源与结果一致，诊断记录每个候选的命中数和状态。
- **AC-02 脚本选择与输入边界（MUST）**：`selector` 支持 CSS 与 `{xpath: "..."}` 并只接受 `script` 节点；多个匹配脚本块按 `index` 选择，越界不自动改选；非脚本节点、空文本、畸形 JSON（含 `NaN`／`Infinity`）、超过 1 MiB 的载荷和缺失路径均有独立、可核对的诊断状态，畸形或超大载荷不静默改读其他脚本块。试跑无网络访问且不写任务、账本或结果。
- **AC-03 字段类型与报价对应（MUST）**：文本、HTML 描述、URL、币种和价格按既有商品字段口径提取与清洗；`price.amount` 接受正数或可解析数字字符串并复用 `take`，拒绝布尔、对象和非法值；`price.currency` 从同一路径/对象绑定，配置 `site.currency` 时过滤不匹配报价，未配置时多币种不比较最低价；取数字段对应规则路径指向的商品对象。
- **AC-04 规则契约与兼容（MUST）**：`schema_version: "1.7"` 接受 `embedded_json` 并继续允许 1.4–1.6 能力；1.6 及更早版本拒绝 `embedded_json`；路径、`index`、`take` 和选择器在加载或预检时给出明确错误；`docs/schema/manifest.schema.json`、构建契约、引擎能力卡与运行时加载器一致；旧规则验证与运行结果不变。
- **AC-05 试跑与前端诊断（MUST）**：`rule-test` 默认报告列出 `embedded_json` 候选与状态且省略样本值，`--show-values` 显示清洗前后值并保留 URL 查询参数脱敏；工作台规则试跑弹窗能显示新状态和报价路径；前端受影响测试、lint、类型检查、设计契约、格式检查与构建通过；后端规则、CLI／运行时与 `ruff` 通过，文档链接与导出复核通过。

## 验证方式与证据

使用本地合成 HTML 脚本块和临时规则覆盖合法标量/列表、缺失路径、类型不符、空文本、非脚本节点、多脚本块与 `index`、畸形 JSON、超大载荷、报价币种绑定与回退。试跑检查使用 `rule-test` 与临时目录，断言无网络调用、无账本写入和默认报告不含样本值。规则加载与 preflight 覆盖 schema 版本、路径校验、JSON Schema 和 CSS/XPath 选择器编译。文档改动后运行链接、示例与导出检查。真实站点验证不在本切片自动范围内。

## 验证记录

2026-12-21，Windows、Python 3.13.13，基线 `14f4042`，使用本地合成 HTML、临时规则与临时目录；未访问真实站点或调用模型。

实现落点：

- **提取器**。`executor/extract.py` 新增 `embedded_json`、严格 JSON 解析（拒绝 `NaN`／`Infinity`）、1 MiB UTF-8 载荷上限、按脚本节点路径缓存、点分路径与列表展开、字段类型处理、价格 `take` 选择、同对象上下文币种绑定与 `site.currency` 过滤；`rule_trial.py` 同时展示 JSON-LD 与内嵌 JSON 的报价路径。
- **规则契约**。`runtime/rule.py` 与 `manifest.schema.json` 增加 `schema_version: "1.7"` 和 `embedded_json`，1.7 继续允许 1.4–1.6 能力；1.6 及更早拒绝 `embedded_json`。`executor/manifest.py` 校验选择器、路径格式、`index` 与非价格字段的 `take`；预检复用统一选择器编译。
- **试跑与界面**。`RuleTrialDialog.tsx` 补充 `index_out_of_range`、`not_script_node`、`payload_too_large`、`invalid_json`、`missing_path`、`wrong_type`、`invalid_value` 的中文状态；`PagePreviewWindow.test.tsx` 覆盖新状态文案。
- **文档与构建契约**。更新 `docs/19`、`docs/08`、`docs/22`、`docs/engine/engine-capabilities.md` 和 `builds.py` 规则契约提示；同步规格索引与交接页。

| 范围 | 实测结果 |
| --- | --- |
| 基线定向回归 | 新增规则/提取用例在实现前 12 项失败或报错（缺少 `embedded_json` 与 schema 1.7，JSON Schema 拒绝 `embedded_json` 与 1.7）；CLI 试跑 2 项报 `unsupported schema_version: '1.7'` | 已复现 |
| 规则组 | `rules` 162 项通过：合法标量与列表、字段类型、目标商品路径、报价币种过滤/绑定/歧义/不匹配回退、缺失路径、类型不符、非法取值、空脚本、非脚本节点、多脚本块与 `index`、畸形 JSON（含 `NaN`／`Infinity`）、超大载荷回退、transform 拒绝回退、XPath 选择器、schema 1.7 接受与 1.6 拒绝、非法路径/序号/`take`/选择器 | 通过 |
| 运行时与 CLI | `runtime` 186 项通过；其中 `rule-test` 内嵌 JSON 报告检查候选提取器、命中数、状态、报价路径、默认省略值与 `--show-values` 预览，畸形载荷返回 `invalid_json` 与校验失败退出码 | 通过 |
| 构建组 | `build` 234 项通过；规则契约提示更新后既有构建流程回归通过 | 通过 |
| API 组 | `api` 539 项通过；规则加载、工作台与页面预览回归通过 | 通过 |
| 静态检查 | `ruff check app` 通过 | 通过 |
| 前端验证 | `npm run verify` 通过：lint、typecheck、design:check、Vitest 125 文件 875 项、Prettier 格式检查与生产构建 | 通过 |
| 文档检查 | `python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、导出与 ZIP 复核通过；本 spec 在运行 `--require-tracked` 前纳入 git | 通过 |
| 常驻入口 | `python scripts/serve_dev.py restart` 后状态显示与当前工作区一致；`GET /workbench` 返回 200，`GET /api/system` 返回 200，服务日志无新增异常；未启动真实采集或调用模型 | 通过 |
| 范围边界 | 仅新增字段提取能力与 schema 1.7；未实现 JS 赋值解析、发现侧 `embedded_json`、通用 GET JSON 映射、多值字段拼接或新 transforms；旧 schema 规则结果不变 | 符合 AC-04 |

### 边界与回退

只解析 `<script>` 元素文本中的严格合法 JSON；脚本内容含非 JSON 赋值、JSON 被 HTML 字符串内的 `</script>` 提前截断或超过 1 MiB 时返回对应诊断并继续 fallback。未配置 `site.currency` 且报价路径出现多个币种时不会跨币种取最低价；需要规则用更具体路径或先确定币种。回退按提交撤回提取器、schema 1.7 校验、诊断文案和文档，旧规则和任务数据无需迁移。

2026-12-21 项目方收到验收范围与上述证据后确认验收通过。

## 回退

按提交回退 `embedded_json` 提取器、1.7 版本校验、诊断文案和文档改动。规则文件与既有任务数据无需迁移；旧 schema 规则不经过新增分支。
