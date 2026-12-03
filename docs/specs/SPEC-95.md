---
title: 采集路径展示（P0）
spec_id: SPEC-95
document_type: spec
status: draft
owner: OpenCode
design: ../95-采集路径与运行复盘设计.md
updated: 2026-12-03
---

# SPEC-95：采集路径展示（P0）

> **状态（2026-12-03）**：草案，待项目方确认 P0 范围和下方“待确认决策”；未获准实现。P1 运行报告、P2 Agent 复盘、P3 经验库不在本 spec，另立后续规格。

## 目标

在运行详情中展示“这次网址是怎么发现的”：规则声明的来源、运行时实际使用的来源、站点地图形式、翻页方式、每来源贡献和样例 URL；并在运行明细的网址表中提供来源和父页面追溯。不调用模型，不改变规则 schema，不改写 `task-result.json`。

## 非目标

- 不新增发现来源类型，不改变 `discovery`／`advance` 的执行语义。
- 不推断“来源回退”，不把多个独立来源写成因果链。
- 不生成运行报告，不调用复盘模型，不建立经验库（P1～P3）。
- 不按 `.gz` 后缀猜测压缩形式；只记录实际 gzip 魔数。
- 不新增数据库表，不迁移历史运行数据。
- 不在运行详情新增顶级页签；只扩展“运行分析”和“运行明细”。
- 不修改 `task-result.json`、商品 CSV、规则文件或任务状态。

## 待确认决策

| 决策 | 本 spec 采用 | 备选 |
| --- | --- | --- |
| 展示落点 | 运行分析“采集路径”卡片 + 网址来源/父页面列；页头摘要作为 SHOULD | 只做运行分析卡片，不做页头摘要 |
| 旧运行压缩形式 | 显示“未记录”，不推断 | 按 `.gz` 后缀标“疑似” |
| `content_encoding` | 有则记录，无则为 `null`；P0 以 gzip 魔数为准 | 为三个 fetcher 都补响应头采集 |
| source 过滤 | 新增 `source` 查询参数，值等于 `discovered_from` | 只在前端搜索 URL，不加过滤 |
| 来源标签 | 前端 `format.ts` 统一映射，API 返回原始值 | 后端返回中文标签 |
| 页头摘要 | SHOULD；复用 `/discovery` 查询 | 推迟到 P0.5 |

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 规格与确认 | OpenCode | `docs/specs/SPEC-95.md`、`docs/specs/README.md`、`docs/95-采集路径与运行复盘设计.md`、`docs/README.md` | 其他历史设计、ADR | 设计评审 | 设计、AC、边界和待确认项可查；状态为 `draft` |
| T-02 运行证据 | OpenCode | `app/src/ecom_crawler/runtime/runner.py`、`app/tests/test_execution.py`、`app/tests/test_control_flow.py` | 发现来源类型、抓取控制流、任务状态机 | T-01 | sitemap 结果写入 `compressed`／`compression`／`origin`；`item_finished` 带 `source`；列出/JSON/索引现有结果字段不丢失 |
| T-03 投影接口 | OpenCode | `app/src/ecom_crawler/runtime/discovery.py`（新）、`app/src/ecom_crawler/web/app.py`、`app/tests/test_task_analysis_api.py` 或新 `app/tests/test_run_discovery.py`、`app/schemas/openapi.json` | 任务账本 schema、运行状态机、规则 schema | T-02 | `GET /api/tasks/{task_id}/discovery` 返回声明/实际/样例/缺口；计数与 `task_items` 一致；旧运行/已清理运行不伪造 |
| T-04 工作项字段 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_web.py` | 商品预览字段、分页行为 | T-03 | `GET /api/tasks/{task_id}/items` 返回 `discovered_from`、`parent_url`；`source` 过滤可用 |
| T-05 前端展示 | OpenCode | `app/frontend/src/lib/api.ts`、`app/frontend/src/lib/format.ts`、`app/frontend/src/features/tasks/TaskDetailPage.tsx`、`app/frontend/src/features/tasks/TaskItemsSection.tsx`、`app/frontend/src/features/tasks/analysis/DiscoveryBudget.tsx` 或新组件、对应测试 | 全局导航、运行控制、构建详情 | T-03、T-04 | 运行分析显示采集路径；网址表显示来源/父页面并可按来源筛选；1280/390 无页面级横向溢出 |
| T-06 验证与文档 | OpenCode | 本 spec、`docs/15-交接.md`、`app/README.md`、`app/schemas/openapi.json`、相关测试 | 历史验收、真实运行数据 | T-02～T-05 | 后端 `api`／`runtime`、`ruff`、前端全量、文档和 OpenAPI 通过；8765 走查记录；不调用模型 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）由协调者更新。本切片不创建真实运行、不调用模型、不修改真实采集数据；验证使用现有运行和合成 gzip fixture。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | `GET /api/tasks/{task_id}/items` 返回 `discovered_from` 和 `parent_url`；缺失时为 `null`；新增 `source` 查询参数按 `discovered_from` 精确过滤；现有分页、排序、`include_description` 和商品预览行为不变。 |
| AC-02 | MUST | sitemap 导航项 `result_json` 至少包含 `sitemap_type`、`compressed`、`compression`、`origin`；`compressed` 由 gzip 魔数判定，`compression` 为 `gzip` 或 `none`，`origin` 为 `rule`、`robots` 或 `sitemap_index`；gzip 解压失败仍返回现有 `sitemap_gzip_error`。 |
| AC-03 | MUST | `GET /api/tasks/{task_id}/discovery` 返回 `declared`、`observed`、`totals`、`samples`、`evidence`；`declared` 读取本次运行冻结的规则文件，规则缺失时返回 `null` 和原因，不回退到任务当前规则。 |
| AC-04 | MUST | `observed` 按 `task_items` 聚合：来源、导航项数、商品网址数、状态分布、listing 的 `advance.type`／页数、sitemap 的索引/子图/压缩、public_json 的分页类型、shopify_json 的 direct/fallback；每个来源最多 3 个样例，总样例不超过 50，不返回完整商品项列表。 |
| AC-05 | MUST | 旧运行缺少 `compressed`／`origin` 时，`evidence.missing` 明确列出，界面显示“未记录”；`task_items` 缺失或运行数据已清理时返回 `available=false` 和原因，不返回伪造的零值完整路径。 |
| AC-06 | MUST | 运行分析页显示“采集路径”卡片：来源贡献表、sitemap 细节、规则说明（`discovery.notes`，标注“构建 Agent 撰写”）、样例 URL；网址表显示来源/父页面并支持来源筛选；不新增顶级页签。 |
| AC-07 | MUST | 1280 和 390 视口无页面级横向溢出；长 URL 截断并保留 `title`；来源筛选、刷新和旧运行/已清理空态可操作；控制台无项目错误。 |
| AC-08 | MUST | 本切片不调用模型，`llm_calls=0`；不修改规则 schema、`task-result.json`、商品 CSV 或任务状态；投影和 items 接口均为只读。 |
| AC-09 | MUST | 后端 `api`／`runtime` 分组、`ruff`、前端全量测试／lint／typecheck／format／build、文档链接／示例／导出和 OpenAPI 快照通过；8765 用现有 listing 运行和 sitemap fixture/运行走查，不新增真实网络请求。 |

## 接口草案

`GET /api/tasks/{task_id}/discovery`：

```json
{
  "task_id": "web-...",
  "task_type": "product",
  "available": true,
  "declared": {
    "entry_url": "https://www.example.com/",
    "sources": [
      {"type": "listing", "url": "https://www.example.com/c/1", "advance": {"type": "page_param", "param": "page"}}
    ],
    "notes": "构建 Agent 撰写的规则说明"
  },
  "observed": {
    "sources": [
      {
        "source": "listing",
        "navigation_items": 31,
        "product_urls": 308,
        "states": {"DONE": 308},
        "variants": {"page_param": 31}
      }
    ],
    "totals": {"product_urls": 308, "processed": 308, "valid": 308, "failed": 0, "pending": 0},
    "sitemaps": [
      {"url": "https://www.example.com/sitemap.xml", "type": "index", "compressed": true, "origin": "robots", "locations": 5, "children": 5}
    ],
    "samples": [{"url": "https://www.example.com/p/1", "source": "listing", "parent_url": "https://www.example.com/c/1"}]
  },
  "evidence": {
    "items_file": true,
    "requests_file": true,
    "missing": []
  }
}
```

约定：

- `declared` 只来自运行冻结规则；规则文件缺失时 `declared=null`，`evidence.missing` 增加 `rule_snapshot`。
- `observed.sources` 按 `task_items.discovered_from` 分组；`product_urls` 是商品工作项数，不是页面卡片数。
- `navigation_items` 是该来源的导航项数；listing 是列表页数，sitemap 是 sitemap/子图数，html_index 是索引页数。
- `variants`：listing 记录 `advance.type`／`param`，sitemap 记录 `sitemap_type`，public_json 记录 `pagination.type`。
- `samples` 每个来源最多 3 条，优先商品项，其次导航项；URL 按现有安全规则截断/脱敏。
- 旧运行没有 `compressed`／`origin` 时，对应字段为 `null`，`evidence.missing` 增加 `sitemap_compression`／`sitemap_origin`。
- `available=false` 用于 `task_items` 缺失或数据已清理；此时不返回空的 `observed` 冒充完整结果。

`GET /api/tasks/{task_id}/items` 新增字段：

```json
{
  "item_type": "product",
  "url": "https://www.example.com/p/1",
  "discovered_from": "listing",
  "parent_url": "https://www.example.com/c/1"
}
```

## 前端映射

在 `lib/format.ts` 集中维护标签，API 返回原始值：

| 原始值 | 显示 |
| --- | --- |
| `sitemap` | 站点地图 |
| `listing` | 分类/列表翻页 |
| `html_index` | HTML 站点索引 |
| `public_json` | 公开 JSON |
| `shopify_json` | Shopify 商品 JSON |
| `entry_links` | 入口页链接 |
| `adapter` | 浏览器适配器 |
| `seed` | 指定种子 |
| `page_param` | 页码参数 |
| `next_link` | 下一页链接 |
| `load_more` | 加载更多 |
| `infinite_scroll` | 无限滚动 |
| `index` | 站点地图索引 |
| `urlset` | 商品 URL 列表 |
| `gzip` | GZip 压缩的 XML |
| `none` | 普通 XML |

未知值显示原值或“未知来源”，不回退成猜测标签。

## 验证

后端：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py runtime -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py all -q
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
python -m uv run --project app python app/tools/export_openapi.py
```

前端：

```powershell
cd app/frontend
npm test
npm run lint
npm run typecheck
npm run format:check
npm run build
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/check_examples.py
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

真实入口：

- 8765 打开现有 listing 运行 `web-d8ac108a2eed` 的运行分析，确认来源为分类/列表翻页、页数、商品网址数和样例。
- 用 sitemap fixture 或现有 sitemap 运行走查索引/urlset、子图、压缩标签；没有 gzip 运行则用合成 fixture 覆盖。
- 打开网址明细，确认来源/父页面列、来源筛选和长 URL 截断；1280／390 无页面级横向溢出。
- 旧运行或清理后运行显示“未记录/不可用”，不出现伪造的完整路径。
- 不启动真实构建、不调用模型、不新增真实站点请求。

## 证据

实现和验收后填写：后端测试项数、前端测试项数、8765 走查运行 ID、截图/证据目录、已知缺口。当前为 `draft`，无实现证据。

## 风险与回滚

- `task_items` 大运行时聚合可能变慢；投影必须用按来源聚合查询和样例上限，不能把全部商品项加载后序列化。
- 旧运行没有压缩/来源字段；界面必须显示“未记录”，不能按 URL 后缀补事实。
- 运行数据已清理时投影不可用；不能返回零值让用户误以为完整。
- 来源标签映射是展示层，不参与采集判断；未知值保留原值。
- 本切片只增字段、接口和 UI；回滚时移除新路由、items 字段和前端卡片即可，不需要回滚数据。
- 不改变 `task-result.json` 和运行状态；投影失败不影响任务本身。

## 待确认

- 是否接受“运行分析卡片 + 网址来源列”为首版落点，页头摘要作为 SHOULD。
- 是否接受旧运行压缩形式显示“未记录”，不做 URL 后缀推断。
- 是否接受 P0 只记录 gzip 魔数，`content_encoding` 有则记录、无则为空。
- 是否接受 P0 不生成运行报告、不调用复盘模型；P1/P2 另立规格。
