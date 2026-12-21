---
title: 单页商品规则试跑与字段诊断
spec_id: SPEC-175
document_type: spec
status: verified
design: ../19-采集规则与任务运行时.md
updated: 2026-12-21
---

# SPEC-175 单页商品规则试跑与字段诊断

操作者可选定一版声明式商品规则、一份保存的原始 HTML 和对应页面 URL，离线核对正式提取的字段、采用来源与回退原因。网页预览提供的是移除脚本的展示 HTML，无法作为 JSON-LD 诊断输入。单页命令提供可重复的证据，也为工作台及 [SPEC-127 T-03](SPEC-127.md#任务与边界) 留出共用提取点。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 正式提取器的可选字段诊断 | Codex | VERIFIED | `app/src/ecom_crawler/executor/extract.py`、`app/tests/test_extractors.py` |
| T2 单页命令、输入边界及结果说明 | Codex | VERIFIED | `app/src/ecom_crawler/cli.py`、`app/src/ecom_crawler/rule_trial.py`、`app/tests/test_cli.py`、本页、`docs/19-采集规则与任务运行时.md` |

首版沿用项目现有 Python、CLI、商品规则加载和 lxml 提取路径。命令只读取本地规则与页面，复用正式商品校验。工作台入口、manual-v0 草稿发布门、元素清单、实时抓取和多页对照另行交付。混合适配器及配置了专用商品源的规则由各自正式路径验证。

## 验收

- `ecom-crawler rule-test --rule <规则包> --html <原始页面> --url <实际响应 URL>` 输出规则版本、页面、已评估候选、获选来源及校验结果。原始 HTML 和 `.html.gz` 归档解压后上限 4 MiB。URL 受规则站点来源与路径约束，输入错误有清晰的退出状态。操作无网络访问，也不创建任务、账本、运行结果或归档。
- 在 HTML、规则及 URL 相同的条件下，启用诊断前后的结果与来源一致。零命中、单值多匹配、空值、清洗拒绝、JSON-LD 报价歧义及后备候选分别可见。只记录实际评估的候选，复合提取器没有单一匹配计数时显示未知。
- 默认省略样本值。`--show-values` 用于本地查看已确认可预览的样本，输出截断后的清洗前后值与最终值。报告省略完整 HTML，不输出选择器参数、URL 凭据及查询参数。
- 用合成 HTML 覆盖报价绑定和 DOM 回退，核对试跑退出码、输出和只读边界。证据留存以默认报告为主。

## 验证记录

2026-12-21，Python 3.13.13。本地合成页面对照使用相同 URL 和规则。启用诊断前后的商品、来源及额外信息一致。

| 场景 | 实际结果 |
| --- | --- |
| 名称回退链含无匹配、空文本、两处匹配但被清洗拒绝，最后由 XPath 选中 | 依次返回 `0/no_match`、`1/no_value`、`2/transform_rejected`、`1/selected` |
| 原始报价 `25 USD` 和 `19 EUR` | 声明 USD 时选 `offers.0.price`。无目标币种时记录 `ambiguous_offer_currency` 并沿既有 DOM 回退取得 `17 EUR` |
| 同一 HTML 的原文与 gzip 归档 | 输出一致，解压后的大小上限生效 |
| 默认报告与值预览 | 默认报告省略样本值。打开预览可看到 `Product: Sample Pack` 经处理得到 `Sample Pack`，样本与图片 URL 的查询值均未进入报告 |

规则组 149 项、CLI／采集执行／Shopify 定向合跑 58 项通过。增加 gzip 读取后，单页试跑 5 项和 Ruff 通过。单页用例还覆盖站点范围、挑战页与退出码、无 DNS 调用和无账本初始化。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py rules -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py runtime -k test_cli -k test_execution -k test_shopify -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py runtime -k RuleTrialCliTests -q
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
```

2026-12-21 验收复跑以 `fa54f0a` 为基线。规则组 149 项、`runtime` 184 项和 Ruff 通过。验收范围为 CLI 的离线单页诊断，覆盖原文与 gzip 一致性、值预览、URL 范围、退出码及只读边界。工作台归档入口的验收见 [SPEC-176](SPEC-176.md#验证记录)。

## 回退

按提交回退命令和诊断接入。规则文件与既有任务数据无需迁移。
