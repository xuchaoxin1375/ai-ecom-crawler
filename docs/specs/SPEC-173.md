---
title: 有下一页的重复商品页继续发现
spec_id: SPEC-173
document_type: spec
status: verified
design: ../22-网址发现与分页策略.md
updated: 2026-12-21
---

# SPEC-173 有下一页的重复商品页继续发现

列表分页经过重复、重叠或被范围过滤的中间页后，仍应发现后续页面的商品。操作者能查到采集结束的依据，并区分确认末页、循环停下和达到预算。遵循[分页停止与证据](../22-网址发现与分页策略.md#停止条件与证据)和[任务状态与计数](../09-任务状态与计数契约.md)。

## 已复现的问题

2026-12-21 在 `e812f83` 使用应用执行入口、临时账本和本机 HTTP 夹具复现。两条夹具的三页商品集合依次为 `[A] → [A] → [B]`。第二页仍指向第三页，第三页为确认末页。

| 场景 | 构造 | 当前结果 |
| --- | --- | --- |
| HTML `next_link` | `/list/1` 含 A 及下一页，`/list/2` 再含 A 且 `rel=next` 指向 `/list/3`，后者含 B | 第三页未请求，只交付 A，任务为 `COMPLETED` |
| 公开 GET JSON `cursor` | `items[].url` 提供商品，`next_cursor_path: next`。前两页返回游标 `second`、`third`，最后一页返回 `null` | 携带 `third` 的页面未请求，只发现 A，任务为 `COMPLETED` |

`runtime/runner.py` 的 `_process_listing` 要求当前页有成功入队项才计算下一页，`_process_public_json` 已算出下一游标，但同样要求 `added > 0` 才入队。`added` 受跨页去重、其他入口预先发现和规则过滤影响。真实站点发生频率未测量。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 分离去重与分页推进，补回归 | Codex | VERIFIED | `app/src/ecom_crawler/runtime/runner.py`、`app/tests/test_execution.py` |
| T2 核对停止记录与兼容性 | Codex | VERIFIED | 本页、`docs/22-网址发现与分页策略.md`、`app/tests/test_stop_evidence.py` |

沿用现有导航项、URL 范围、限速与预算。明确的下一链接或游标与推算页码分别处理。对推算页码保留有界空页或重复页终止，避免一直探测同一目录。状态及外部任务结果结构沿用现有契约。在已有导航项结果里记录具体的分页停止依据，任务终态沿用既有采集模式与预算语义。若必须新增对外停止枚举、历史数据结构或规则配置，先说明兼容影响并补规格。浏览器滚动、站点适配器和工作台规则激活另有边界。

## 验收

- 两个反例都实际请求到第三页，核对预期唯一 URL 集合 `{A, B}`、请求序列和现行导出或发现计数。只检查 `COMPLETED` 或商品数量不足以验收。
- 带有效后续状态的中间页即使全部重复、全部被过滤或被其他入口先发现，也能推进。真实末页无后续状态时结束，无多余请求。
- 覆盖 HTML 链接自环、JSON 游标重复或回环，以及旧有页码／offset 的空页和预算终止。遇到越界或已访问的下一状态按现有范围和防循环约束处理。循环、过滤无法继续及预算截断均须可诊断，记录与确认末页有别。
- 保留带重复筛选参数的查询、既有预算行为和候选去重。暂停或预算续采相关路径受改动影响时，核对恢复后不会跳失下一页或重复接纳商品。

先在本机夹具复现失败，再定向验证。命令可直接选定模块，完成后再按影响补测。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py runtime -k test_execution. -k test_stop_evidence. -q
```

## 验证记录

2026-12-21，Python 3.13，主分支应用环境，临时账本和回环 HTTP 夹具。先加入回归测试，确认旧代码在 HTML 第二页和 JSON 第二页停止。修复后两条路径均实际请求到最后一页，预期与实际集合均为 `{A, B}`。HTML 同时覆盖全过滤中间页与重复筛选参数，JSON 同时覆盖空批次返回新游标。

五个定向测试包含八个场景。另有回环链接、越界链接、多跳游标回环、试采页数上限、推算页码和 offset 的空页停止。导航项使用原有 `next` 和 `stop`，可区分自然终止、已有目标、越界和预算；任务级汇总沿用原有契约。以下均通过，无跳过。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py runtime -k test_execution. -k test_stop_evidence. -k test_control_flow. -k test_shopify. -k test_hybrid. -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py telemetry -k test_run_discovery. -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -k test_start_preserves_filtered_listing_when_paginating -q
```

运行时 69 项（含五个定向测试），投影 5 项，工作台 API 1 项。复用既有暂停与接管回归。本轮验证范围是合成页面、现有控制和同域范围，没有真实站点复采证据。

2026-12-21 验收复跑以 `fa54f0a` 为基线。`runtime` 184 项、发现投影 5 项、`api` 539 项通过。回环 HTTP 夹具核对 HTML 与 JSON 的请求顺序、唯一商品集合、末页和循环诊断，并覆盖旧式分页及现有暂停恢复路径。

## 交付与回退

既有历史结果保留原样，有疑问的运行按相同范围和锁定规则重新采集。回退时还原修复提交。
