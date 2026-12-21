---
title: JSON-LD 商品主体与报价绑定
spec_id: SPEC-174
document_type: spec
status: verified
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

2026-12-21 验收复跑以 `fa54f0a` 为基线。`rules` 149 项与 `runtime` 184 项通过，覆盖同页主商品与推荐商品、跨币种报价、市场适用性、计价单位与现有回退。该轮证据来自合成页面和本地夹具，真实站点结果见下节。

### 真实站点验证（2026-12-21）

2026-12-21 在 `957c5ebb` 使用正式静态提取链路（`Scrapling FetcherSession`、`HtmlPage`、`extract_product`、`validate_product` 与 `ecom-crawler rule-test`）复核 5 个公开站点的 12 份原始页面；16 个未改写页面用例与 13 个基于真实页面记录的受控改写用例全部通过。只读公开页面，未登录、未下单、未启动浏览器；共 21 次目标请求，其中 `sixmoondesigns.com/products/minimalist-v2-ultralight-backpack` 首次 30 秒超时、`mercerine.com` 返回 503，均未进入结论。出口为本机直连；六门设计页面由站点按 `country`/cookie 本地化呈现市场币种。证据在仓库外 `workbench/spec-174-real-sites-20261221/`（`README.md`、`reports/evidence.json`、`reports/rule-test/`、`samples_manifest.json`、规则与样本）。

| 页面（真实未改写） | 候选主体、选中的报价与最终值 | 回退或失败原因 |
| --- | --- | --- |
| `https://www.sixmoondesigns.com/products/cnoc-curn`（默认 CNY、cookie US、cookie DE 三份市场快照） | 主体 `/products/cnoc-curn#product`；CNY/USD/EUR 规则分别取同一 `offers.price`：125.00 CNY、18.00 USD、17.95 EUR | USD 规则读取 CNY 页面时 JSON-LD 报价被目标币种过滤，回退页面 meta 得 125.00 CNY，未把 CNY 标成 USD |
| `https://www.sixmoondesigns.com/products/swift-x-ultralight-backpack`（CNY 与 USD 市场快照） | ProductGroup `/products/swift-x-ultralight-backpack#product` 与 126 个内联变体；`min_positive` 取 CNY 1724.00（`hasVariant.96.offers.price`）与 USD 250.00；显式 `first_positive` 取 CNY 2585.00（`hasVariant.0.offers.price`） | 页面 meta/首变体价为 CNY 2585.00 与 USD 375.00，与变体最低价区分 |
| `https://javaestate.com/products/torani-syrup-6-pack-1l-pet-mix-match-1` | ProductGroup `#product`；10 个变体中 1 个 0.00 USD，`min_positive` 与 `first_positive` 均取 57.60 USD（`hasVariant.1.offers.price`） | 零价变体被排除，不使整品为零 |
| `https://javaestate.com/products/java-jacket-drink-sleeves-8-24-oz-copy` | ProductGroup `#product`，唯一变体 0.00 USD | 金额为空，校验报 `zero_or_missing_price` |
| `https://javaestate.com/products/ghirardelli-white-chocolate-sweet-ground-powder`、`.../ghirardelli-sauce-pump` | 各单 Product `#product`；25.49 USD、11.10 USD，均取 `offers.price` | 无 |
| `https://decohappy.com/fr/products/sticker-mural-pour-enfant-carte-du-monde-politique-coloree` | ProductGroup `#product`；4 个 EUR 变体，`hasVariant.0.offers.price` 取 102.90 EUR | 无 |
| `https://www.tognar.com/dominator-elite-race-paste-wax-ns1p-100g/` | 同页两个 Product；选中带 `mainEntityOfPage` 的 `.../#Product`，`offers.price` 取 120.00 USD | 另一个同价 Product 无 `@id`/关联，未被选中 |
| `https://www.skatepro.es/218-36511.htm` | Product（`sku=351441`）`offers.price` 取 69.95 EUR；`priceSpecification` 含 StrikethroughPrice 99.95 EUR | 仅声明 `offers.priceSpecification.price` 的规则报 `no_eligible_offer`，金额为空并报 `zero_or_missing_price` |

受控改写用例均以真实保存页面与真实报价记录为基础并明确标注为派生页。两份真实 Java Estate Product（粉末 25.49 USD 与酱泵 11.10 USD）互换顺序后均稳定选中页面主体粉末 25.49 USD；去掉区分用 `url`/`@id` 后诊断 `json_ld_subject_unresolved`，名称回退 `h1`、价格与币种回退 `og:price:*`，仍得 25.49 USD。真实 cnoc 三市场快照合并为同页 USD/EUR/CNY 报价数组后，USD 规则取 `offers.0` 的 18.00 USD、EUR 规则取 `offers.1` 的 17.95 EUR，旧规则固定下标币种路径仍绑定所选 EUR 报价；GBP 或未声明目标币种时 JSON-LD 不供价，JSON-LD-only 规则报缺价缺币种，带 DOM 回退规则回退页面 meta 的 18.00 USD。真实 Decohappy 4 个变体标注 `eligibleRegion`/`ineligibleRegion` 后 FR 取 150.90 EUR、DE 取 102.90 EUR；同一真实变体包装 `priceSpecification`（含划线价 50.00、未税、2 KGM）后取 `hasVariant.0.offers.priceSpecification.1.price` 102.90 EUR 并保留 `unit={"value":"2","unitCode":"KGM"}` 与 `basis=exclusive`，不同计价单位（lb/box）报 `incomparable_offer_units` 不取最小值。

与修复前 `cae0879` 对照相同 19 个场景：旧实现复现关联商品抢占（取 11.10 USD）、多币种拼接（17.95 配 USD）、忽略市场区域取 102.90、取划线价 50.00；新实现均按对应报价与市场取值。旧规则结果变化样本与理由：`sixmoons` 旧构建规则在 `swift-x` 两个真实页的 `name` 由首变体名变为 ProductGroup 名（CNY 页在 USD 规则下价格/币种数值仍 2585 CNY，来源由 JSON-LD 改为 meta；USD 页 375.00 USD 不变，固定下标 `hasVariant.0` 路径保留）；`javaestate-r05` 在 Torani 与 Java Jacket 真实 ProductGroup 页的 `name` 由首变体名变为组名、币种由 USD 变为空（该规则未声明 `hasVariant.offers.*`，旧/新均缺金额并报 `zero_or_missing_price`）；`decohappy-fr-a08` 在真实 ProductGroup 页仍得 102.90 EUR，来源由 JSON-LD 改为 DOM（同样未声明 `hasVariant`）；`sixmoons` 旧规则在 cnoc EUR/CNY 页（规则币种 USD 与页面市场不一致）数值不变、来源由 JSON-LD 改为页面 meta。结果未变化样本：`javaestate-r05` 在粉末与酱泵页、`sixmoons` 旧规则在 cnoc USD 页、`skatepro` 现行激活规则。

本地回归以 `957c5ebb` 复跑：`rules` 149 项通过，`runtime -k test_execution -k test_shopify` 31 项通过，Ruff 通过。限制：只覆盖 5 个公开站点的单页样本，不代表全站或长期稳定；未找到自然同页多币种的真实商品页，多币种、区域与税价/单位组合由真实页面记录受控改写验证；未运行真实模型构建，未改动 8765 账本。2026-12-21 项目方验收通过。

## 交付与回退

旧规则文件无需迁移。同页多个商品缺少关联、混合币种缺少目标、报价单位不可比时，既有规则可能改用后备来源或产生现行校验结果。报价细节保留在提取结果的 `extras` 中，账本和 CSV 沿用原有字段。回退以还原修复提交为主，规则版本仍按既有激活流程处理。
