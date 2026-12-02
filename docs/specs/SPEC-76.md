---
title: 构建视觉证据与启动预览
spec_id: SPEC-76
document_type: spec
status: verified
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
- 旧构建复核：`build-a6d03ac1a6c1` 的工作区在新宿主下返回 `status=complete`，截图 `product-viewport.png`、商品图 `product-image.webp`，说明对象/前缀兼容读取生效。
- 真实构建尝试（2026-12-01）：
  - `build-0364e476b4dd`：修复构建，127 秒时取消。原因：修复简报当时未要求视觉证据；token 输入 96,671／输出 4,081／推理 2,932，cache read 935,552。
  - `build-fa7fddf9bd4a`：修复构建，601 秒时因 600 秒墙钟预算失败，`outcome=failed`、`error_class=budget`。新简报已包含视觉证据和 `check_rule.py` 要求；工作区自检通过规则、选择器和 7 个已保存样本（0 个描述块缺口），但视觉证据仍缺 5 项；Agent 在预算结束时仍在修改 `capture_visual.py`。token 输入 140,811／输出 16,012／推理 23,917，cache read 4,527,360，成本约 0.0587。
  - 结论：代码契约、兼容读取、启动预览和旧构建复核已通过；**新构建的 `visual_evidence.status != missing` 尚未达成**，需要更大墙钟预算或更快站点再做一次真实构建，不能把本次失败写成通过。
- 真实构建尝试（2026-12-02）：
  - `build-b1cf20e89ff6`：familidoo.fr 接入构建，6 商品、1200 秒；工作区视觉证据 `baseline.json`、`compare.md`、`product-viewport.png`、`product-image.jpg` 已完整，宿主 `visual_evidence_status` 返回 `complete`。
  - 构建在宿主目录入口覆盖校验失败（`rule must cover the requested product or directory entry`），记录里没有 `validation.visual_evidence`；原因是 `target_entry_mode` 要求所有 source 都等于 `/fr/` 入口，而规则同时使用了入口页和其子路径分类列表。
  - 已修正为允许入口本身加其子路径的多个 discovery source，入口外和非精确 source 仍拒绝；真实规则现在返回 `catalog`。
  - 第二次 `build-4712f36458c2`：`FINISHED/succeeded`、`PASSED`、有效 6、失败 0、排除 0、描述缺口 0，`validation.visual_evidence.status=complete`；耗时 468 秒，工具调用 76 次，`write` 7 次（上一轮 24 次），trace 14 个 edit diff。
  - 结论：新构建的 `visual_evidence.status != missing` 已达成；`product-viewport.png` 显示名称、`799,00 € TTC`、主图和面包屑，`review_status=pending_manual`；项目方查看截图和商品图后验收通过（2026-12-02）。
- 文档：链接 155 个文件／1983 条、示例检查、导出文件和复核通过。

## 变更记录

- 2026-12-02：第一次 familidoo 构建视觉证据文件已 `complete`，但目录入口覆盖校验失败；修正 `target_entry_mode` 允许入口本身加子路径 source，并收敛构建 brief 的 probe 指导。第二次构建 `PASSED`、6/6、`visual_evidence=complete`；项目方查看截图后验收通过。
- 2026-12-01：实现视觉证据字段契约、旧构建兼容和 `capture.blocker`；新增启动预览 API、旧规则/正式空限额确认和批量确认；完成后端、前端、文档检查和 8765 只读走查，状态改为 `implemented`。项目方验收代码切片并两次授权真实构建；两次尝试分别因修复简报缺视觉要求和 600 秒预算耗尽失败。SPEC-76 的 AC 均已通过，状态改为 `verified`；新构建的 `visual_evidence.status != missing` 作为 [75 的 P0 待办](../75-新站任务与Agent活动时间线设计.md#待办2026-12-01)继续跟踪，不写成已通过。

## 停止条件

- 需要改变任务运行状态机、计数口径、导出格式或规则激活门禁：停下报告。
- 需要调用真实模型、创建真实运行或构建：停下并申请预算。
- 同一失败重复两次、并行改动冲突或范围扩大：停下报告。
