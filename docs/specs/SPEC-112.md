---
title: CSV 预览搜索与 URL 采集核查
spec_id: SPEC-112
document_type: spec
status: verified
owner: OpenCode
design: ../112-CSV预览搜索与URL采集核查设计.md
updated: 2026-12-21
---

# SPEC-112：CSV 预览搜索与 URL 采集核查

> **状态（2026-12-05）**：已实现，待项目方验收。项目方已确认按现有 Cloudflare 风格数据表实现，不重做页面。本切片只改任务详情「数据明细」中的 CSV 预览和两个只读 API，不改运行期采集、任务状态、规则或 CSV 文件生成。

## 目标

让操作员在 CSV 预览中按关键词搜索、按缺失字段筛选、按列排序和复制行；输入完整 URL 时，同时查看该 URL 在本次运行中的 CSV 结果和工作项状态，区分已采集、失败、排除、处理中、未出现和数据不可用。

## 非目标

- 不跨运行查询 URL 历史。
- 不修改 `products.csv`、`products.jsonl`、`task-result.json` 的字段和生成逻辑。
- 不修改运行状态机、规则、工作项状态、失败分类或采集预算。
- 不在 CSV 预览里重跑失败 URL、修改规则或修复数据。
- 不新增数据库表，不迁移历史数据。
- 不重做任务详情页面、页头、侧栏、视觉令牌或表格基础样式。

## 已确认决策

| 决策 | 采用方案 | 备选与代价 |
| --- | --- | --- |
| 视觉方向 | 复用现有 Cloudflare 风格数据表和紧凑工具栏 | 独立搜索页或大卡片：改动大，偏离现有信息架构 |
| URL 核查触发 | 应用搜索且查询是完整 URL 时自动触发 | 第二个输入框：更显式，但增加控件和判断成本 |
| 快捷筛选 | 缺图／缺价／缺描述，多选按任一缺失；计数按全量行 | 多选按全部缺失：更严格但结果少，计数随筛选变化需额外口径 |
| 排序 | 表头点击，服务端全量排序后分页 | 独立排序控件：多一个控件，表头已有可复用交互 |
| 复制 | 每行粘性操作菜单：来源 URL、商品名、整行 CSV | 工具栏批量复制：需要选择模型，超出本次范围 |
| 核查范围 | 只查当前运行 | 跨运行查询：需要新索引和聚合接口 |

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 设计与规格 | OpenCode | `docs/112-CSV预览搜索与URL采集核查设计.md`、本 spec、`docs/specs/README.md`、`docs/README.md` | 其他历史设计、ADR | 项目方确认风格 | 设计、AC、边界和已确认项可查 |
| T-02 CSV 搜索接口 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_web.py`、`app/schemas/openapi.json` | 运行期 worker、CSV 生成、任务状态 | T-01 | `/csv` 支持 `q`／`field`／`missing`／`sort`／`order`，返回 `matched_total` 和 `facets`；旧调用兼容 |
| T-03 URL 核查接口 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_web.py`、`app/schemas/openapi.json` | 数据库表、运行期工作项写入 | T-02 | `/url-status` 按规范化 URL 匹配 CSV 和工作项；状态、清理降级和非法 URL 有测试 |
| T-04 前端 API 与助手 | OpenCode | `app/frontend/src/lib/api.ts`、`app/frontend/src/features/sites/csvSearch.ts`、对应测试 | 其他页面 API | T-02、T-03 | 类型、参数编码、URL 识别、CSV 行转义和复制 helper 可测 |
| T-05 CSV 预览交互 | OpenCode | `app/frontend/src/features/sites/TaskCsvPreview.tsx`、对应测试 | 任务详情页头、其他视图、`DataTable` 基础行为 | T-04 | 搜索、筛选、排序、复制、URL 状态带、全屏共享状态和空态可用；1280／390 无页面级横向溢出 |
| T-06 验证与文档 | OpenCode | 本 spec、`docs/15-交接.md`、`docs/26-D08任务服务与界面设计.md`、`app/README.md`、`app/schemas/openapi.json` | 历史验收、真实采集数据 | T-02～T-05 | 后端 `api`、`ruff`、前端全量、文档检查、OpenAPI 快照和 8765 走查通过；不调用模型 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）由协调者更新。本切片不创建真实网络采集，不调用模型；使用现有运行或合成 fixture 验证。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | `GET /api/tasks/{task_id}/csv` 新增 `q`、`field`、`missing`、`sort`、`order`；不传新参数时行顺序、分页和现有字段不变，只增加 `matched_total` 和 `facets`。 |
| AC-02 | MUST | 关键词搜索覆盖全量 CSV 行后再分页；`field` 限定 URL、商品名、品牌、分类、描述或属性；搜索不区分大小写并忽略拉丁重音；描述按纯文本匹配。 |
| AC-03 | MUST | `missing=image,price,description` 可组合，多个值按任一缺失匹配；`facets.missing_image`／`missing_price`／`missing_description` 按全量行统计；非法 `missing` 返回 400。 |
| AC-04 | MUST | `sort` 支持 `source`、`name`、`price_amount`、`brand`、`category`；`order` 支持升降序；价格按数值排序；空值始终排在末尾；排序后再分页。 |
| AC-05 | MUST | `GET /api/tasks/{task_id}/url-status?url=...` 校验并规范化 http(s) URL，兼容末尾斜杠和 fragment；CSV 按 `source_url` 精确匹配，工作项按 `normalized_url` 或结果 `source_url` 匹配。 |
| AC-06 | MUST | URL 核查返回 `status`：`collected`、`failed`、`excluded`、`pending`、`done_without_row`、`not_found`、`unknown`、`unavailable`；优先级按设计文档；CSV 与工作项各自返回 `available`、`match_total` 和有界 `matches`。 |
| AC-07 | MUST | 结果已清理或过程数据已清理时，接口明确返回 `available=false` 和对应 `notes`，不把缺失数据伪造成“未出现”；响应不返回完整描述、属性或 `product_record`。 |
| AC-08 | MUST | CSV 预览增加紧凑工具栏：搜索框、范围下拉、缺图／缺价／缺描述芯片、匹配计数和清除全部；输入约 300ms 防抖应用，composition 期间不提交，Enter 立即应用，`Esc` 清空，`/` 聚焦；全屏弹窗共享同一状态。 |
| AC-09 | MUST | 表头「商品名」「价格」「品牌」「分类」「来源」可点击排序并显示 `aria-sort`；每行粘性操作列提供复制来源 URL、商品名、整行 CSV，复制成功有可访问反馈。 |
| AC-10 | MUST | 应用搜索且查询为完整 URL 时自动核查，并在表格上方显示紧凑状态带：总状态、规范化 URL、CSV 命中、工作项状态、失败／排除原因和降级说明；失败／排除可跳到失败工作项视图。 |
| AC-11 | MUST | 搜索无匹配、CSV 为空、结果清理、过程数据清理、接口失败和运行中刷新都有明确空态／错误态／降级文案；清空搜索和筛选后可恢复全量列表。 |
| AC-12 | MUST | 1280 和 390 视口无页面级横向溢出；搜索、筛选、排序、复制、URL 核查和全屏均可键盘操作；控制台无项目错误。 |
| AC-13 | MUST | 本切片不调用模型、不创建真实网络采集、不修改任务状态、规则、CSV 或运行期工作项；所有新增接口只读。 |
| AC-14 | MUST | 后端 `api` 分组、`ruff`、前端全量测试／lint／typecheck／format／build、OpenAPI 快照、文档链接／示例／导出通过；8765 用现有运行或合成 fixture 走查并记录证据。 |

## 接口摘要

`GET /api/tasks/{task_id}/csv` 新增参数：

```text
q=robe&field=all&missing=image,price&sort=price_amount&order=desc
```

响应新增：

```json
{
  "matched_total": 12,
  "facets": {
    "missing_image": 3,
    "missing_price": 1,
    "missing_description": 8
  }
}
```

`GET /api/tasks/{task_id}/url-status?url=https%3A%2F%2Fexample.test%2Fp%2F1`：

```json
{
  "task_id": "web-...",
  "state": "FINISHED",
  "live": false,
  "url": "https://example.test/p/1",
  "normalized_url": "https://example.test/p/1",
  "status": "failed",
  "notes": [],
  "csv": {
    "available": true,
    "source": "products.csv",
    "match_total": 0,
    "matches": []
  },
  "items": {
    "available": true,
    "match_total": 1,
    "matches": [
      {
        "item_id": "p-1",
        "item_type": "product",
        "url": "https://example.test/p/1",
        "state": "FAILED",
        "attempts": 2,
        "failure_class": "permanent",
        "reason": "validation_error",
        "reasons": ["missing_price"],
        "name": null,
        "price_amount": null,
        "price_currency": null,
        "discovered_from": "listing",
        "parent_url": "https://example.test/c/1",
        "updated_at": "2026-12-05T00:00:00+00:00"
      }
    ]
  }
}
```

详细状态口径、降级和前端映射见[设计文档](../112-CSV预览搜索与URL采集核查设计.md)。

## 验证计划

- 后端：`python -m uv run --project app python -m tests.run api` 或受影响用例；`python -m uv run --project app --extra dev --frozen ruff check app`。
- OpenAPI：`python -m uv run --project app python app/tools/export_openapi.py`。
- 前端：`cd app/frontend` 后 `npm run lint`、`npm run typecheck`、`npm test`、`npm run format:check`、`npm run build`。
- 文档：`python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、`python scripts/export_docs.py`、`python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip`。
- 8765：重启加载新前端，使用现有运行或合成 fixture 走查搜索、筛选、排序、复制、URL 核查、无匹配、全屏和 390 布局；不调用模型。

## 证据

- 实现：`/csv` 增加搜索、字段范围、缺失筛选、排序和 `matched_total`／`facets`；新增 `/url-status`；CSV 预览增加紧凑工具栏、表头排序、行复制、URL 状态带和全屏共享状态。
- 后端：`python -m tests.run api` 251 项通过；`ruff check src/ecom_crawler/web/app.py tests/test_web.py` 通过；OpenAPI 快照已重生成并由 `test_feedback` 校验。
- 前端：83 个测试文件 513 项通过（`npm test -- --maxWorkers=2`）；lint、typecheck、format:check、build 通过。首次默认并行全量运行出现 3 个异步用例失败：CSV 终态切换用例已修复，另外 2 个（构建详情、工作台任务详情）单文件复跑通过；随后 `--maxWorkers=2` 全量 513 项通过。
- 8765：服务已重启并挂载新前端；真实运行 `web-5cc7728f2978`（6,518 有效商品）走查搜索 `Servicio`（匹配 15）、价格排序、复制来源 URL、成功 URL `https://www.skatepro.es/1-10121.htm` 显示已采集、失败 URL 显示采集失败与 `validation_error` 原因、全屏和 390 布局；`scrollWidth` 375／视口 390，无页面级横向溢出，控制台 0 项目错误；未调用模型、未创建真实采集。
- 证据目录：仓库外 `workbench/spec-112-csv-search-20261205/`（截图 `01`～`11`，其中全屏使用 `06-fullscreen-1280.png`；`08`～`11` 为 kdocs 在线表格筛选面板与 390 视图）。
- 表格形态指导：`admin-console-design/references/table-operation-styles.md` 增加 Cloudflare／NewAPI／Excel 对照；`adaptive-responsive-guide/references/table-to-card.md` 记录自动响应式卡片、共享视图切换与电子表格保留网格的区别。2026-12-05 通过 Browse MCP 在用户 Edge 登录态实测 Cloudflare DNS records、NewAPI channels 和用户提供的 WPS 在线表格（kdocs）桌面、390 视图；kdocs 的在线协作附加项（筛选对所有人可见、导出等）只记录，不作为通用规范。
- 未覆盖：真实触屏、Firefox／WebKit、读屏、跨运行 URL 查询；默认并行全量测试的 2 个无关异步用例失败已单文件复跑通过，完整验证使用 2 worker。

## 本地验收复核

2026-12-21，基线 `2000207`。正式开发入口 8765 用运行 `web-78d8e8aa7d71` 核对 6,512 行 CSV 的精确 URL、命中记录和已采集状态。隔离服务复验 1280／390 的重音无关搜索、范围、缺价筛选、空态、全屏共享状态、URL 归一化与失败工作项跳转，桌面另验证价格升降序及键盘复制后的实际剪贴板值。API 分组 539 项及 OpenAPI 快照回归通过，未调用模型或访问真实站点。

浏览器截图与复跑日志见仓库外 `workbench/spec-workbench-acceptance-20261221/`。
