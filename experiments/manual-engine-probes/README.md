# 通用人工采集引擎前置探针（SPEC-127 T-03/T-04）

两个只读探针，回答“正式实现前最不确定的两件事”：manual 字段规格能否直接复用现有提取原语（T-03），通用记录能否存进现有运行结果管线（T-04）。旧版 SPEC-127 已于 2026-12-22 归档，探针结论仍被新版[通用人工采集规则与编辑器设计](../../docs/127-人工采集规则编辑器设计.md)引用为事实依据；探针代码不是生产实现，验证通过的片段在正式任务中迁入 `app/` 时仍需补生产级测试。

## 运行

在仓库根目录：

```powershell
app\.venv\Scripts\python.exe -X utf8 experiments/manual-engine-probes/probe_t03_extract_elements.py
app\.venv\Scripts\python.exe -X utf8 experiments/manual-engine-probes/probe_t04_storage.py
```

退出码 0 表示行为用例全部通过；输出中的 `FINDING` 是已文档化的限制，不是探针失败。

## T-03 结论（试跑与元素清单）

- manual 字段规格与 `executor.extract.extract_field` 一对一兼容：sources 直接作为 fallbacks（css_text/css_attr/css_html/xpath_*/title/breadcrumb/canonical/constant 逐项命中），字段 transforms（含新增 `max_length` 超长拒绝后继续下一来源）语义一致。试跑 API 不需要第二套提取器，只需要只读编排与逐字段结构化结果。
- **限制 1：`json_ld` 只解析 Product/ProductGroup 块。** Article 块的 `headline` 返回 None。T-03 实现时必须二选一：给 manual 的 json_ld 来源加通用块解析（按 `@type` 或任意块路径），或在 P0 界面/文档中明示该来源只适用于商品块。不能静默返回空。
- **限制 2：多匹配静默取第一条。** 整页 `css_text` 命中多个元素时只返回第一个、无提示。试跑 API 必须返回每条来源的匹配计数，非多值字段命中数 ≠1 时在验证中告警。
- 元素选择器生成原型 5/5 唯一：`#id` 唯一时用 id，否则 `tag.class:nth-of-type(n)` 路径逐级上溯，生成后回查子树计数 ==1 才算可用。选择器不唯一或类名不可表达时，清单应如实标记，不假装精确。
- 子树即页面可行：列表行片段构造成 `HtmlPage` 后行内提取与相对 URL 解析成立，前提是调用方传入列表页 URL 作为 base。该路径只证明 P1 列表模型的技术可行性，P0 不实现。

## T-04 结论（运行存储与分流）

- `task_items.result_json` 是 TEXT 列，通用记录 JSON（嵌套、数组、null）原样往返成功：存储层不需要为 manual 记录新增列或新表。
- 商品形状假设集中在 runner 两处：`executor/runner.py`（ExtractedProduct 3 处、validate_product 2 处）与 `runtime/runner.py`（validate_product 4 处），`extract.py` 3 处。manual 分流应在这两处按 schema 版本分支，商品路径不动；不需要推翻结果管线。
- 发布路径现成可用：`store.create_rule_version` 与 `RuleVersion.notes` 已存在，manual 候选不需要改账本结构；草稿表 `manual_drafts` 是唯一新增表（T-02）。
- 剩余风险在 T-04 实现时验证：任务结果的聚合/导出入口（data 页、CSV 导出）默认按商品列渲染，manual 任务需按输出映射渲染或明确降级展示；该项在 T-04 联调清单中逐项核对，缺口新开切片，不在本探针结论内假装已覆盖。
