---
title: 构建视觉证据与启动预览
spec_id: SPEC-76
document_type: spec
status: implemented
owner: OpenCode
updated: 2026-12-01
design_doc: ../76-构建视觉证据与启动预览设计.md
---

# SPEC-76 构建视觉证据与启动预览

## 目标

让宿主稳定识别构建产出的视觉证据，并在创建采集运行前显示规则版本、市场、模式、限额和范围；旧规则和正式空限额必须显式确认。

## 非目标

- 不把视觉证据升级为硬门禁，不改变 `PASSED` 判定。
- 不改变任务运行状态机、计数口径、导出格式和规则激活门禁。
- 不改批次启动、目录导出和站点规则所有权。
- 不在本轮调用真实模型或创建真实运行。

## 任务与边界

| 任务 | 内容 | 负责人 | 允许修改 |
| --- | --- | --- | --- |
| T-01 | 视觉证据契约、兼容读取、阻断状态和测试 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/tests/test_visual_evidence.py`、构建简报和生成的 `AGENTS.md` 模板 |
| T-02 | 启动预览 API、有效限额和确认参数 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_workbench.py` |
| T-03 | 启动预览对话框、任务树/任务详情/规则抽屉/运行详情接入、批量确认 | OpenCode | `app/frontend/src/lib/api.ts`、`features/workbench/WorkbenchStartDialogs.tsx`、`WorkbenchPage.tsx`、`WorkbenchTaskDetailPage.tsx`、`WorkbenchRuleDrawer.tsx`、`features/tasks/TaskDetailPage.tsx`、对应测试 |
| T-04 | 文档、8765 走查和证据 | OpenCode | `docs/44`、`docs/66`、`docs/75`、`docs/specs/SPEC-76.md`、`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md` |

共享文件由协调者更新；本切片不改采集运行状态机和导出契约。

## 验收条件

- AC-01：视觉证据基线使用 `capture.screenshot`／`capture.product_image` 字符串；宿主也接受 `screenshot.path`／`image.path` 和 `out/evidence/visual/` 前缀，归一化后文件存在即 `status=complete`。
- AC-02：`capture.blocker` 非空时返回 `status=blocked` 和原因；缺文件仍返回 `missing` 并列出缺项；构建备注能区分缺失和阻断。
- AC-03：构建简报和生成的 `work/AGENTS.md` 给出最小 `baseline.json` 示例，明确相对路径和阻断字段。
- AC-04：`GET /api/workbench/tasks/{node_id}/start-preview` 返回规则版本、站点生效版本、市场、模式、有效限额、限额来源、目标范围和警告/阻断；不改账本。
- AC-05：正式模式生产启动且 `max_urls`／`max_products`／`max_seconds` 任一为 `null` 时，预览要求确认；`POST /start` 缺少 `acknowledge_unlimited` 返回 409，带确认后成功。
- AC-06：任务版本落后于站点生效版本时，预览要求确认；`POST /start` 缺少 `acknowledge_stale` 返回 409，带确认后成功。
- AC-07：任务树、任务详情、规则抽屉和运行详情启动前显示预览；确认复选框默认不勾选；1280／390 无页面级横向溢出。
- AC-08：批量启动先读预览；有确认项时显示批量确认，确认后带对应参数启动；无需确认时保持直接启动。
- AC-09：后端受影响测试、`ruff`、前端 `lint`／`typecheck`／`test`／`format:check`／`build`、文档链接和导出复核通过；8765 用户入口加载新构建并完成只读走查。

## 验证

```powershell
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -k start_preview -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q
cd app/frontend
npm run lint
npm run typecheck
npm test
npm run format:check
npm run build
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

8765 走查：

- 任务树启动、任务详情“新建运行”、规则抽屉“新建运行”和运行详情“新建运行”打开预览。
- 正式空限额和旧规则默认不勾选，未勾选时启动按钮不可用。
- 390 宽度无页面级横向溢出；不确认、不创建运行。

## 证据

- 后端：`api` 249 项、`build` 165 项、`ruff check app` 通过；新增 `test_start_preview_requires_formal_unlimited_ack`、`test_start_preview_requires_stale_rule_ack`，视觉证据检查 6 项通过。
- 前端：372 项测试、`lint`、`typecheck`、`format:check`、`build` 通过；新增 `WorkbenchStartDialogs.test.tsx` 和批量确认用例。
- 8765：任务详情 `n-8ee61d90377e` 的“新建运行”、任务树同名节点、规则抽屉“新建运行（2026.11.27-1）”、运行详情 `web-04d8694573fe` 的“新建运行”和待接入任务 `n-63a70a8d33b4` 的“接入并生成规则”均打开预览；正式空限额警告默认不勾选，勾选后按钮才可用；批量启动 6 个任务显示统一确认框；390 宽度页面无横向溢出，批量列表改为堆叠行后可读。
- 截图在仓库外 `workbench/spec-76-start-preview-20261201/`：`spec76-task-detail-preview-1280.png`、`spec76-tree-preview-1280.png`、`spec76-bulk-preview-390.png`。
- 未创建运行、构建或调用模型；真实模型构建未执行，`visual_evidence.status != missing` 的最终验证待预算授权。
- 文档：链接 153 个文件／1971 条、示例检查、导出 163 个文件和复核通过。

## 变更记录

- 2026-12-01：实现视觉证据字段契约、旧构建兼容和 `capture.blocker`；新增启动预览 API、旧规则/正式空限额确认和批量确认；完成后端、前端、文档检查和 8765 只读走查，状态改为 `implemented`，等待用户验收。真实新构建和正式删除类操作不在本轮。

## 停止条件

- 需要改变任务运行状态机、计数口径、导出格式或规则激活门禁：停下报告。
- 需要调用真实模型、创建真实运行或构建：停下并申请预算。
- 同一失败重复两次、并行改动冲突或范围扩大：停下报告。
