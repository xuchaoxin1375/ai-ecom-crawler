---
title: JSON-LD 商品主体与报价绑定
spec_id: SPEC-174
document_type: spec
status: implemented
design: ../19-采集规则与任务运行时.md
updated: 2026-12-21
---

# SPEC-174 JSON-LD 商品主体与报价绑定

在同页有多个商品或多条报价时，字段须来自当前目标商品，金额、币种和计价单位能追到同一条适用于任务市场的报价。目标无法确定时，按既有字段回退、验证或排除流程交代原因。字段口径见[价格及币种](../02-数据标准与导出.md#价格及币种)。

## 已复现的问题

2026-12-21 在 `e812f83` 用本地合成 HTML 直接调用现有 `HtmlPage` 和 `extract_field`。

| 场景 | 构造与实际结果 |
| --- | --- |
| 主体被推荐商品抢占 | 页面 URL 与 canonical 均为 `/p/main`。JSON-LD 先列有 SKU、URL 和报价的 Related，再列相同结构的 Main。当前排序条件并列，选择了 Related |
| 报价被独立取数拼接 | 同一 Product 含 `25 USD`、`19 EUR`。金额从 `offers.price` 取最小正值，币种从 `offers.priceCurrency` 取首个值。两个字段分别返回 `19` 和 `USD`，没有对应的原始报价 |

第一个问题位于 `executor/extract.py` 的 `HtmlPage.json_ld_product`。第二个问题来自金额和币种分别遍历与选择路径。合成反例证明取数路径存在风险，未测量真实站点发生率。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 主体选择和报价绑定 | Codex | IMPLEMENTED | `app/src/ecom_crawler/executor/extract.py`、`app/tests/test_extractors.py` |
| T2 已有规则回归与验证口径说明 | Codex | IMPLEMENTED | 本页、`docs/19-采集规则与任务运行时.md`、`app/tests/test_option_json_ld.py`、`app/tests/test_pipeline.py` |

保留统一字段提取器、有序回退、现行 CSV 形状和已生效规则版本。优先采用明确的同页关系和现存访问范围内可核对的 URL、canonical 或标识。遇到 ProductGroup，先确认和目标主体的关系。随后按任务市场筛选报价，再按业务价型、单位和正价口径选择。既有市场级币种配置只在来源确属同一店面及市场时适用。若修复必须引入新规则键、扩大到 Shopify 专用通道或修改通用价格校验，先单独说明影响和迁移安排。

## 验收

- 主商品与推荐商品顺序互换时，结果稳定指向主商品。覆盖推荐对象也有 SKU 和报价、存在多组 Product／ProductGroup，以及候选无足够匹配证据。歧义可诊断，并能沿既有回退获取可信字段。
- 两个不同币种的报价对照分别以目标 USD 和 EUR 市场执行，结果须与对应原始报价一致。覆盖多币种数据但任务市场无法可靠对应时的回退或失败。价格与币种能关联到选中的同一条报价，单值字段回退也要复验。
- 同一市场内按现行价格契约处理多个变体、零价或缺价条目，保留显式 `first_positive` 行为和现有含税／税前策略。对只有单一报价、现有 DOM 回退、属性组和旧规则运行已有回归。出现旧规则结果变化时，列明受影响样本与理由。
- 证据至少包括页面 URL、候选对象标识、选中的报价与最终值，说明回退或失败原因。保持证据在受控范围内。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py rules -q
```

## 验证记录

2026-12-21，Python 3.13.13。先在旧实现复现主体误选、歧义候选静默取首项和多币种拼接，再执行同一批合成页面回归。

| 页面与候选 | 修复后的取值与原因 |
| --- | --- |
| `https://example.test/products/pack`，`PACK` 与 `RELATED` | 两种顺序均选中 URL 匹配的 `PACK`。两组同页候选缺少可区分的链接时，名称由 `h1` 回退取得 |
| 同页 `#pack`、`#pack-group`、`#related-group` | `WebPage.mainEntity` 指向 `#pack`，变体列表绑定 `#pack-group`。目标商品无关联组时，DOM 选项保留 |
| 同页 `25 USD` 与 `19 EUR` | USD 规则选 `offers.0.price`，EUR 规则选 `offers.1.price`。未声明币种或目标为 GBP 时，两条报价均不能供最终取价；生产校验可报告缺价和缺币种 |
| 同页 `19 EUR` 仅适用 DE、`25 EUR` 仅适用 FR、`15 EUR` 排除 FR | FR 规则取 `25 EUR`。报价含 `eligibleRegion`／`ineligibleRegion` 时按可识别的国家代码判断 |
| 同页 `offers.0.priceSpecification.1.price` | 取 `19 EUR`，保留计价数量 `2 KGM` 与未税口径。声明为划线价的候选被排除；不同计价单位的可用报价无法直接取最小值时走回退 |

规则组 148 项通过，含旧规则的单报价、最低变体正价、`first_positive`、DOM 回退和 CSV 示例。运行时定向 30 项通过，覆盖本地执行、离线重放和 Shopify 相关路径。Ruff 通过。证据来自合成页面与本地 fixture，真实站点待验收。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py rules -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py runtime -k test_execution -k test_shopify -q
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
```

2026-12-21 验收复跑以 `fa54f0a` 为基线。`rules` 149 项与 `runtime` 184 项通过，覆盖同页主商品与推荐商品、跨币种报价、市场适用性、计价单位与现有回退。现有证据来自合成页面和本地夹具，真实站点验收仍待补。

## 交付与回退

旧规则文件无需迁移。同页多个商品缺少关联、混合币种缺少目标、报价单位不可比时，既有规则可能改用后备来源或产生现行校验结果。报价细节保留在提取结果的 `extras` 中，账本和 CSV 沿用原有字段。回退以还原修复提交为主，规则版本仍按既有激活流程处理。
