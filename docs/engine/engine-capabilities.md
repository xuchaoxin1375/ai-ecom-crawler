---
title: 引擎能力卡
version: 2026.12.28-1
updated: 2026-12-28
applies_to: app/src/ecom_crawler/runtime
---

# 引擎能力卡

> 这是构建 Agent 写规则前的**能力摘要**，不是完整契约。与正文冲突时，以[采集规则与任务运行时](../19-采集规则与任务运行时.md)、[网址发现与分页策略](../22-网址发现与分页策略.md)、[构建 Agent Harness 集成与使用说明](../37-构建Agent-Harness集成与使用说明.md)和运行时代码为准。修改运行时能力后，同一 PR 必须检查本卡是否需要升版本。

## 发现来源

| 来源 | 当前支持 | 注意 |
| --- | --- | --- |
| `entry_links` | 从入口页按选择器取链接 | 最小来源；相对链接以实际获取页为基准 |
| `sitemap` | `urlset`、`sitemapindex`、gzip、robots `Sitemap:` 行 | 索引子图可用 `sitemap_patterns` 筛选；不解析 robots 的其他规则 |
| `listing` | 单列表种子；`page_param`、`next_link`、浏览器 `load_more`／`infinite_scroll`；`schema_version: "1.8"` 可用 `row` 按商品卡片／表格行提取行内候选 | 先验证页码或 `rel=next` 是否可直接取页，再考虑点击／滚动；`row` 的行内链接与字段必须使用行内相对选择器 |
| `html_index` | 按选择器和分类正则做有限深度递归 | 深度、链接数和新增量都受任务预算约束 |
| `public_json` | GET JSON；`page`、`offset`、`cursor` 分页 | cursor 的真实站点证据仍少；POST／GraphQL 未实现 |
| `shopify_json` | 从 `/products.json` 映射商品，描述不足时可回退商品页 | 需要 `schema_version: "1.3"` 及以上；单商品 `.js`／`.json` 未实现 |
| `adapter` | `kind: hybrid` 的包内子进程发现 | 商品页仍走声明式 `fetch`／`extract`；虚拟列表走 adapter，不扩声明式 DSL |

`embedded_json` 只作为商品字段提取器使用（见下）；它作为发现来源、站内搜索和通用 `program` 方案未接入运行时，不要把设计目标写成已支持能力。

构建期 `probe.py sources` 只是只读观察与选路证据（见[构建期接口候选探针设计](../143-构建期接口候选探针设计.md)）：它不新增发现来源、不自动生成规则，也不代表 POST／GraphQL／会话能力可用。

## 推进方式

| 方式 | 适用 | 边界 |
| --- | --- | --- |
| `page_param` | URL 可直接寻址的页码／查询参数 | 优先级最高；保留排序、筛选和市场状态 |
| `next_link` | 页面提供 `rel=next` 或稳定下一页链接 | 不假设参数名；以实际 `href` 为准 |
| `load_more` | 浏览器中点击按钮追加条目 | 仅追加型列表；需要浏览器引擎 |
| `infinite_scroll` | 浏览器滚动追加条目 | 可指定滚动容器；仅追加型；虚拟列表需 adapter |
| `offset`／`cursor` | 公开 JSON 分页 | offset 已有有界实测；cursor 真实站点待补 |

正式采集忽略规则级 `max_pages`／`max_sitemaps` 等发现上限，跟随站点的下一页或页参数到自然结束；任务级预算、URL 数和时长仍是硬边界。试采可使用规则级上限。

## 获取引擎

| 能力 | 支持 | 边界 |
| --- | --- | --- |
| `static` | 静态 HTML、公开 JSON | 默认首选；不执行页面脚本 |
| `http_json` | 公开 JSON GET（如 `public_json` 导航） | 不是通用 API 客户端；POST／GraphQL／认证接口未实现 |
| `browser` | Chromium／Chrome 渲染；有界 `load_more`／`infinite_scroll` | 不执行任意 JS、复杂点击序列或表单提交 |
| `stealth` | Scrapling stealth 获取；挑战页按 ADR 0021／0022 有界处理 | 登录、付费、年龄门、地区限制和明确拒绝不绕过 |
| 出口 | 规则／任务记录代理或直连；构建选择一次出口 | 构建、验证和后续采集使用同一出口；不静默切换 |

## 提取、校验与输出

- 字段回退支持 CSS 和 XPath（`css_text`／`css_attr`／`css_html`、`xpath_text`／`xpath_attr`／`xpath_html`）；XPath 不支持命名空间、扩展函数或变量。
- 字段回退支持 `embedded_json`（`schema_version: "1.7"`）：用 `selector` 选择 `<script>` 节点、`index` 在多个匹配块中选择、`path` 读取严格合法 JSON；只解析纯 JSON，不执行 JavaScript，载荷上限 1 MiB。`price.amount` 可配 `take: min_positive`，并与同对象上下文或 `site.currency` 绑定币种；解析失败、超限、缺路径、类型不符等状态可在试跑诊断中查看。
- listing 来源支持 `schema_version: "1.8"` 的 `row`（`selector`、可选 `id`、`fields` 仅限 `name`／`price.amount`／`price.currency`／`primary_image_url`）。行内链接与字段在匹配行上求值，XPath 必须相对（以 `.` 开头），行字段仅允许 `css_*`、`xpath_*`、`constant` 和 `price_pair`；不完整报价不进入候选。行候选只在详情页抓取后补全缺失核心字段，不直接产出商品；`rule-test --scope rows` 与工作台试跑「列表行」可查看行诊断。
- 字段级 `transforms`、`preset`、选项组、描述状态和 `audit.blocks` 按规则 schema 执行。
- `category`／`breadcrumb` 不是必填字段；不要加入 `required_fields` 或字段级 `required`。
- 输出分 discovery 的 URL 清单和 product 的 9 列 CSV；`task-result.json` 是机器合同，不手写业务状态。
- 停止原因、预算、排除与失败分类以 `09` 和 `19` 为准；`200` 不单独证明拿到有效内容。

## 已知缺口

- `embedded_json` 发现来源、站内搜索、POST／GraphQL、认证接口未实现；发现侧 `embedded_json` 与商品字段的 `embedded_json` 提取器不是同一能力。
- listing `row` 仅用于声明式商品规则的候选补全；仅凭行数据直接产出商品、adapter／sitemap／public_json 行取数、行编号进入商品记录或 CSV 未实现，真实站点证据待补。
- 声明式层不支持替换式虚拟列表、任意点击序列和复杂表单；虚拟列表按 hybrid adapter 处理。
- `cursor` 分页主要是 fixture／有界验证，真实站点证据不足。
- 跨机租约、跨机浏览器配额和分布式 worker 不在当前范围。
- `scrapling-official` 描述框架本身；不能把上游能力、版本或示例当成本项目已经支持的规则能力。

## 参考

- [采集规则与任务运行时](../19-采集规则与任务运行时.md)
- [网址发现与分页策略](../22-网址发现与分页策略.md)
- [构建 Agent Harness 集成与使用说明](../37-构建Agent-Harness集成与使用说明.md)
- [构建环境与依赖基线](../20-构建环境与依赖基线.md)
- [Stealth 挑战引擎](../adr/0021-stealth挑战引擎.md)
- [挑战页处理边界](../adr/0022-挑战页处理边界.md)
- [构建期接口候选探针设计](../143-构建期接口候选探针设计.md)
- `scrapling-official`：上游 Scrapling 官方 skill，按需读取框架能力和限制。

## 变更触发

出现以下变化时，同一变更必须检查本卡并升 `version`：

- 新增或移除发现来源、推进方式、fetch 引擎或商品来源。
- 改变正式采集的预算、停止、重试、覆盖或输出语义。
- 新增已知缺口，或把契约草案／fixture 能力提升为生产支持。
- Scrapling 依赖版本或本项目对其使用边界发生实质变化。
