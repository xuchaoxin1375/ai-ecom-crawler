---
title: JSON-LD 商品主体与报价绑定
spec_id: SPEC-174
document_type: spec
status: draft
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
| T1 主体选择和报价绑定 | 待认领 | PLANNED | `app/src/ecom_crawler/executor/extract.py`、`app/tests/test_extractors.py` |
| T2 已有规则回归与验证口径说明 | 待认领 | PLANNED | 本页、`docs/19-采集规则与任务运行时.md`、`app/tests/test_option_json_ld.py`、`app/tests/test_pipeline.py` |

保留统一字段提取器、有序回退、现行 CSV 形状和已生效规则版本。优先采用明确的同页关系和现存访问范围内可核对的 URL、canonical 或标识。遇到 ProductGroup，先确认和目标主体的关系。随后按任务市场筛选报价，再按业务价型、单位和正价口径选择。既有市场级币种配置只在来源确属同一店面及市场时适用。若修复必须引入新规则键、扩大到 Shopify 专用通道或修改通用价格校验，先单独说明影响和迁移安排。

## 验收

- 主商品与推荐商品顺序互换时，结果稳定指向主商品。覆盖推荐对象也有 SKU 和报价、存在多组 Product／ProductGroup，以及候选无足够匹配证据。歧义可诊断，并能沿既有回退获取可信字段。
- 两个不同币种的报价对照分别以目标 USD 和 EUR 市场执行，结果须与对应原始报价一致。覆盖多币种数据但任务市场无法可靠对应时的回退或失败。价格与币种能关联到选中的同一条报价，单值字段回退也要复验。
- 同一市场内按现行价格契约处理多个变体、零价或缺价条目，保留显式 `first_positive` 行为和现有含税／税前策略。对只有单一报价、现有 DOM 回退、属性组和旧规则运行已有回归。出现旧规则结果变化时，列明受影响样本与理由。
- 证据至少包括页面 URL、候选对象标识、选中的报价与最终值，说明回退或失败原因。保持证据在受控范围内。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py rules -q
```

## 交付与回退

使用同一批页面做新旧提取对照。保留输入、选中来源和输出字段，确认历史产物可追溯。回退以还原修复提交为主，涉及规则版本的取舍按现有激活流程处理。当前证据仅覆盖修复前的两个本地反例，修复与回归待执行。
