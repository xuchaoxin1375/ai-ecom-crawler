---
title: 规则选择器统一支持 CSS 与 XPath
document_type: adr
status: Accepted
validation: partial
updated: 2026-12-02
---

# ADR 0039：规则选择器统一支持 CSS 与 XPath

## 状态与适用范围

**Accepted**（2026-12-02，验证 partial）。项目方确认规则引擎的字段提取和网址发现都要支持 XPath，并选择统一 selector 值作为 YAML 表示法：字符串继续表示 CSS，XPath 写成 `{xpath: "..."}`。实现、后端回归和 3 个基准站的真实样本已完成；项目方验收待确认。

适用于 `kind: declarative` 规则和 `kind: hybrid` 规则中由应用内置引擎执行的选择器，包括字段回退、选项组、价格对、排除项、描述审计块、`entry_links`／`listing`／`html_index` 的链接选择器、`next_link`、`load_more`、`infinite_scroll` 和 `item_selector`。不改变业务字段口径、任务状态、计数、规则包摘要或 `hybrid` adapter 的发现契约；adapter 内部的 `item_selector`／`container` 仍由 adapter 自己解释，不进入本 ADR 的统一选择器语义。

`wait_selector` 是 Playwright 选择器，不是 lxml 选择器：字符串原样交给 Playwright，已经可以使用 Playwright 的 `xpath=...` 语法；它不参与离线 CSS/XPath 编译，也不要求 `schema_version: "1.6"`。

## 背景

- 面包屑分类是 XPath 的典型优势场景：同一面包屑可能混用 `<a>`、`<span>` 和纯文本节点，需要按位置取最后一级、排除 `Home`，CSS 选择器表达起来更绕。
- 项目方在旧采集器中已经积累 XPath 面包屑规则；当前规则引擎只接受 CSS，无法直接复用这类表达。
- 运行时基于 lxml；`lxml.cssselect` 只覆盖 CSS 子集，`docs/30` 已记录 `:not(:first-of-type)` 这类解析通过但执行失败的问题。XPath 可以作为 CSS 表达力不足时的补充。
- 只加面包屑一种能力不能覆盖发现侧的 XPath 需求；项目方确认按“字段 + 发现全部支持”落地。

## 决策

### 统一 selector 值

规则中的选择器统一接受两种值：

- 非空字符串：CSS 选择器，保持旧规则兼容。
- 单键映射 `{xpath: "..."}`：XPath 1.0 表达式。

示例：

```yaml
discovery:
  link_selector:
    xpath: "//a[contains(@class, 'product-card')]"

extract:
  fields:
    category:
      fallbacks:
        - type: breadcrumb
          selector:
            xpath: >-
              //nav[contains(@class, 'breadcrumb')]//a
              | //nav[contains(@class, 'breadcrumb')]//span
          drop_last: true
          exclude: ["Home", "Accueil"]
```

统一值可用于 `link_selector`、`product_link_selector`、`next_link.selector`、`load_more.button_selector`、`infinite_scroll.container`、`item_selector`、`group_selector`、`label_selector`、`option_selector`、`radio_selector`、`price_pair.gross.selector`／`pretax.selector`、`exclude_selectors` 和 `audit.blocks[*].selector`。

字段提取新增三种 XPath 类型，避免让 `css_*` 名称承载 XPath：

- `xpath_text`：取第一个非空结果，元素取文本，`text()`／属性结果直接使用。
- `xpath_attr`：取第一个非空属性值，支持 `absolute` 和 `srcset` 语义。
- `xpath_html`：取第一个元素的 inner HTML，支持 `exclude_selectors`。

`compose` 的 `parts` 同样支持这三种类型；`breadcrumb` 继续使用语义化的 `drop_last`／`exclude`，只把 `selector` 换成统一值。`category`／`breadcrumb` 仍是可选的尽力而为字段：规则按 `breadcrumb` → JSON-LD `category` → 站点特定容器的 fallback 顺序尝试，同一站点的不同商品页结构可能不同，命中不同来源或全部未命中都正常；缺失时保持空值并记录原因。规则编写约定不把 `category` 加入 `validate.required_fields`、`validate.assertions` 或字段级 `required: true`；提取层对字段一视同仁，所有字段共用同一套有序 fallback，也不会因为某个 fallback 为空而停止尝试后续候选。

### 校验与预检

- `schema_version: "1.6"` 是使用 XPath 的规则契约版本；`1.0`～`1.5` 保持原语义。
- 规则加载器校验选择器值：字符串必须非空；XPath 映射只能包含一个非空 `xpath` 键。
- 构建、直接启动、托管 worker 和 `preflight` 共用同一预检：CSS 用 `lxml.cssselect.CSSSelector` 编译，XPath 用 `lxml.etree.XPath` 编译；错误在联网前返回，报告带 `syntax` 和字段路径。
- `css_text`／`css_attr`／`css_html` 仍要求 CSS 字符串；需要 XPath 时改用对应的 `xpath_*` 类型，避免类型名与语义不一致。
- `wait_selector` 继续由 Playwright 解释，预检跳过；`load_more`／`infinite_scroll` 的 XPath 在传给 Playwright 前转换为 `xpath=...`。
- `content_audit` 的固定容器／排除项是浏览器内 CSS，不改变；规则的 `audit.blocks` 和 `exclude_selectors` 走统一值，由宿主 lxml 执行。

### 错误与回滚

- XPath 语法错误按 `SELECTOR_INVALID` 处理，报告包含 `syntax: "xpath"`；不进入请求预算。
- XPath 第一版不支持命名空间前缀、扩展函数和自定义变量；需要时再单独扩展。
- 若新能力出现回归，可回退到只接受 CSS 的加载器；已使用 XPath 的规则必须保留 `schema_version: "1.6"`，不会在旧运行时静默降级。旧规则不受影响，无需数据迁移。

## 机制

```mermaid
flowchart TD
    A["规则 YAML"] --> B{"选择器值"}
    B -->|字符串| C["CSS 选择器"]
    B -->|{xpath: ...}| D["XPath 表达式"]
    C --> E["preflight: lxml.cssselect.CSSSelector"]
    D --> F["preflight: lxml.etree.XPath"]
    E --> G{"编译通过?"}
    F --> G
    G -->|否| H["SELECTOR_INVALID + syntax + path"]
    G -->|是| I["运行时查询分发"]
    I --> J["字段回退 / 选项组 / 价格对 / 审计块"]
    I --> K["链接发现 / next_link / 列表推进"]
    K --> L["Playwright 列表动作: xpath=..."]
```

## 备选方案

| 方案 | 结论 | 原因 |
| --- | --- | --- |
| 只支持面包屑 XPath | 否决 | 项目方确认字段和发现都要支持；单点能力会在下一次发现侧需求时重复改契约 |
| 字符串前缀 `xpath=//...` | 否决 | 改动小但把语法藏在字符串里，校验、文档和错误提示都更弱 |
| 每个选择器键增加 `*_xpath` 键 | 否决 | 键数量翻倍，发现、选项组、排除项和审计块都要维护两套键 |
| 规则级 `selector_syntax` 全局开关 | 否决 | 无法在同一规则中混用 CSS 和 XPath，且与浏览器选择器冲突 |
| 统一 selector 值 `{xpath: ...}` | 采用 | 旧规则零迁移、可混用、可统一校验和预检 |

## 后果

- 规则可以复用旧采集器的 XPath 表达，面包屑分类不再受 CSS 子集限制。
- 同一规则可以 CSS-first、只在必要位置使用 XPath；构建 Agent 的 brief 必须明确优先 CSS，避免生成脆弱的绝对 XPath。
- 规则契约增加一种选择器语法，测试和文档需要覆盖两条编译路径；运行时代码量不大，主要成本在校验、预检、浏览器转换和回归。
- `schema_version` 升到 `1.6`；所有旧版本规则保持可执行。

## 验证

- 合成 fixture 覆盖：XPath 文本／属性／HTML、混合节点面包屑、`drop_last`、`exclude`、`exclude_selectors`、相对 URL 和 `srcset`。
- 预检覆盖：合法 XPath、非法 XPath、`wait_selector` 跳过、错误路径和 `syntax`。
- 发现覆盖：XPath `link_selector`、`next_link.selector`，以及浏览器列表动作的 `xpath=` 转换。
- 兼容覆盖：`1.5` 及以下旧规则加载和执行不变；使用 XPath 但声明 `1.5` 的规则被拒绝。
- 文档检查：`python scripts/check_docs_links.py --require-tracked`、`check_examples.py` 和文档导出。

实现与回归（2026-12-02）：`app/tests/test_extractors.py`、`test_preflight.py`、`test_rule_preflight.py`、`test_execution.py`、`test_browser_actions.py`、`test_rule_diff.py` 和 `test_schema.py` 覆盖上述场景；后端 `all -q` 四片共 862 项通过，`ruff`、文档链接、示例和导出复核通过。真实站点验证在 `familidoo.fr`、`ecolaines.com` 和 `mapetitemercerie.com` 各取 3 件商品，共 9／9 有效、0 失败；其中 `ecolaines.com` 同时验证了 XPath 面包屑和 XPath 列表发现，详细记录见[验收基准站点](../12-验收基准站点.md#2026-12-02-xpath-选择器真实站点验证)。8765 已重启并通过健康接口和首页检查；项目方验收待确认。

## 关联

- [采集规则与任务运行时](../19-采集规则与任务运行时.md)
- [采集方案与兼容契约](../08-采集方案与兼容契约.md)
- [字段级后处理与组合设计](../60-字段级后处理与组合设计.md)
- [规则层与爬虫框架边界](0007-规则层与爬虫框架边界.md)
- [规则包摘要与离线预检](0033-规则包摘要与离线预检.md)
