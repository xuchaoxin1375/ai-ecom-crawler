---
title: Webshare 离线实例恢复与配置目标保护
spec_id: SPEC-134
document_type: spec
status: verified
owner: OpenCode
design: ../132-代理健康检查与mihomo启动设计.md
visual_review: 8765 实际入口（2026-12-17）：`/proxies` 在线实例列表出现 `mihomo/webshare`（mixed 17397、8 个入口）；工作台恢复后的运行日志逐条显示代理出口 `http://127.0.0.1:17406` 且结果为 `DONE`。
updated: 2026-12-17
---

# SPEC-134：Webshare 离线实例恢复与配置目标保护

> **状态（2026-12-17，verified）**：项目方 2026-12-17 验收通过，随修复提交 `7f72a14` 落地；采集运行继续在后台执行。

## 用户结果

计算机重启后，应用托管的 `mihomo/webshare` 即使没有运行，也会重新出现在「代理监控」的离线实例列表里，并能在代理不可达弹窗或代理页直接启动；启动后依赖 `17406` 等 Webshare 国家出口的暂停运行可以正常继续。Webshare 配置页不再把无关实例（例如 Clash Verge）当作目标，避免误应用配置。

## 范围与非目标

范围：

- 后端：`proxy/discovery.py` 新增从持久化记录构造配置候选的辅助函数；`proxy/service.py` 在实例发现时合并应用自己的 Webshare 目标实例（`proxy/webshare/state.json` 的 controller、live 配置和运行目录），并收紧 Webshare 配置目标选择。
- 测试：`test_proxy_health` 覆盖状态恢复、离线可启动和端口匹配；`test_proxy_webshare_config` 覆盖无关实例不被选为目标。
- 文档：本 spec、[132](../132-代理健康检查与mihomo启动设计.md) 增补、规格索引、交接、`app/README.md` 与 [124](../124-代理监控与出口控制设计.md) 状态行。

非目标：

- 不自动启动 mihomo，不提供停止或重启。
- 不改变 Webshare 配置生成、应用与回滚语义，不新增或修改接口。
- 不修改任务状态机、采集引擎与前端布局。

## 验收条件

- AC-01 离线恢复：`proxy/webshare/state.json` 存在且 live 或运行配置可读时，实例发现返回该候选；进程离线时 `status=offline`、`startable=true`，保留 label、controller、config_path、home 与 listener。
- AC-02 健康匹配：代理 URL 命中该实例的 mixed 或 listener 端口时，`details.proxy.instance` 返回该离线实例及可启动标记，消息引导启动并重试。
- AC-03 目标保护：Webshare 配置目标优先按状态记录的 `instance_id`、controller 匹配；找不到 Webshare 候选时返回无目标，不回退到 Clash Verge 等无关实例。
- AC-04 真实恢复：从面板启动该实例后控制口就绪；暂停运行恢复成功并持续产生成功项，代理出口字段显示任务配置的 Webshare 端口。
- AC-05 校验：后端代理相关测试与 `ruff` 通过；8765 实际入口和接口验证通过。

## 任务与边界

| 任务 | 负责人 | 允许修改 | 不可修改 | 依赖 | AC | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 后端实例恢复与目标保护 | OpenCode | `app/src/ecom_crawler/proxy/discovery.py`、`app/src/ecom_crawler/proxy/service.py`、`app/tests/test_proxy_health.py`、`app/tests/test_proxy_webshare_config.py` | 代理配置生成、应用回滚、任务状态机、接口契约 | 既有发现与健康门禁 | AC-01、AC-02、AC-03 | `test_proxy_health`、`test_proxy_webshare_config`、`api -k proxy`、`ruff` | 见验证记录 | VERIFIED |
| T-02 真实恢复与文档 | OpenCode | 本 spec、`docs/132-*.md`、`docs/specs/README.md`、`docs/15-交接.md`、`docs/124-*.md`、`app/README.md` | 业务口径 | T-01 | AC-04、AC-05 | 8765 代理页、工作台运行日志、恢复接口 | 见验证记录 | VERIFIED |

## 验证记录

- 后端定向：`python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -k proxy -q` 通过 156 项（含新增 2 项）；`ruff check app` 通过。
- 重启 8765 后 `GET /api/proxies/instances` 返回 `mh-3e8b406c3b`（`mihomo/webshare`，offline、startable、8 个入口）；启动前 `GET /api/workbench/tasks/n-ff444e03c9a6/start-preview` 的 `details.proxy.instance` 已能匹配该实例。
- 从面板同一接口 `POST /api/proxies/instances/mh-3e8b406c3b/start` 启动成功（PID 10376，controller 19397）。经 `http://127.0.0.1:17406` 实测 `cp.cloudflare.com/generate_204` 返回 204、`www.skatepro.es` 返回 200。
- 恢复 `web-78d8e8aa7d71` 返回 202 并进入 `RUNNING`；事件 `task_started` 后新增 `item_finished` 全部 `failure_class=None`，代理出口为 `http://127.0.0.1:17406`；截至验证时 `processed_products` 从 4,783 增至 4,833、`valid_products` 4,687→4,737、请求约 40 次/分，任务继续运行。
- 浏览器实际入口：`/proxies` 显示 `mihomo/webshare` 在线（mixed 17397、8 个入口）；`/workbench` 显示 SkatePro España 运行中、进度与成功日志随刷新增长，控制台未见错误。
- 未测：再次重启服务后从浏览器点击离线实例「启动」的完整视觉链路（启动前已用同一后端接口验证离线候选与 startable）；未运行几何脚本，本次没有前端布局或组件改动。
- 项目方验收：2026-12-17 会话确认验收通过并提交（`7f72a14`）；采集运行继续在后台执行。
