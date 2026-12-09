---
title: 运行日志代理出口字段
spec_id: SPEC-129
document_type: spec
status: verified
owner: OpenCode
design: ../88-运行日志请求结果与阅读交互设计.md、../64-请求日志与任务明细收敛设计.md、../59-任务运行分析Tab设计.md
updated: 2026-12-09
---

# SPEC-129：运行日志代理出口字段

> **状态（2026-12-09，已验收）**：逐请求遥测与 `item_finished` 事件新增脱敏代理入口标签 `proxy`，工作台运行日志与任务详情请求日志同源展示并支持按出口筛选。字段只标识入口，不解析同一入口后的上游节点。契约落在 [88](../88-运行日志请求结果与阅读交互设计.md)、[64](../64-请求日志与任务明细收敛设计.md)、[59](../59-任务运行分析Tab设计.md) 的增补行。项目方 2026-12-09 验收通过。

## 用户结果

- 运行中切换代理入口（如任务改走另一个 listener 端口、改任务代理后续跑）后，工作台运行日志和请求日志能逐行看出每次尝试走的是哪个入口、哪一行开始变了。
- 直连、无效配置和旧记录分别显示“直连”“无效代理”“未知”，不互相冒充。

## 非目标

- 不解析 mihomo 同一入口后的上游节点轮换（round-robin、selector 切换）；那需要接 controller 连接链路，另立设计。
- 不做切换分段标记行，不做按出口聚合的运行分析序列。
- 不回填历史 `requests.ndjson` / `events.ndjson`；旧记录保持未知。
- 不改变任务代理的绑定与生效时机：任务仍是一个固定代理字符串，运行中不热切换。

## AC

| 编号 | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | static/browser/stealth 三引擎每次尝试都在 `requests.ndjson` 写 `proxy` 标签：实际生效的代理入口脱敏（userinfo 为 `***`、无 path/query）、无代理为 `direct`、配置无效为 `invalid`；浏览器以 launch 配置为准，规则自带 `browser.proxy` 时记录规则值 |
| AC-02 | MUST | `item_finished` 事件带最终一次尝试的同名 `proxy`；无抓取（预取/取消收尾）不写 |
| AC-03 | MUST | 旧事件派生：事件缺 `proxy` 时按 URL+时间从请求记录补齐；匹配记录本身无该字段时不写、不冒充直连 |
| AC-04 | MUST | 请求日志 API 返回 `items[].proxy`（旧记录 `null`），读取时重新脱敏，手改文件里的凭据不进响应 |
| AC-05 | MUST | 请求日志高级筛选支持 `proxy`（等于/不等于/包含/开头是等/有值/无值），自由搜索可命中出口标签；非法字段仍按既有规则拒绝 |
| AC-06 | MUST | 工作台运行日志新增「代理出口」列（桌面显示、窄屏隐藏，详情 JSON 可见）；任务详情请求日志新增「代理出口」列；两处口径一致 |
| AC-07 | MUST | 后端定向测试、`ruff`、前端 `verify`（lint/typecheck/design:check/test/format:check/build）通过；8765 重启后实际页面走查 |

## 已知缺口

- 同一监听入口后 mihomo 内部换节点或 round-robin 轮换多成员：入口标签不变，无法从日志区分；列头 `title` 已注明该边界。
- 任务摘要的代理入口仍是任务当前配置值，改配置后历史段也会显示新值（既有口径，本切片不改）。
- 归档复用（archive reuse）未真正发请求的行没有尝试记录，出口显示未知，与状态码“未知”同口径。

## 任务与边界

| 路径 | 说明 |
| --- | --- |
| `app/src/ecom_crawler/runtime/telemetry.py` | `request_proxy_label` 脱敏标签助手 |
| `app/src/ecom_crawler/runtime/fetcher.py`、`browser.py`、`stealth.py`、`worker.py` | 三引擎写入标签并放入 `FetchResult.meta` |
| `app/src/ecom_crawler/runtime/runner.py` | `_remember_fetch` 透传到事件 |
| `app/src/ecom_crawler/runtime/request_log.py` | 归一化、筛选、搜索、旧事件派生 |
| `app/frontend/src/lib/api.ts`、`features/workbench/*`、`features/tasks/TaskRequestLogSection.tsx` | 类型、两处列与筛选字段 |
| `app/tests/test_request_telemetry.py`、`test_request_log.py`、`test_control_flow.py` 及前端对应测试 | 回归覆盖 |
| `docs/59`、`docs/64`、`docs/88`、`docs/15-交接.md`、本 spec 与规格索引 | 契约与交接 |

## 验证证据

- 后端定向 39 项（`test_request_log`、`test_request_telemetry`、`test_task_requests_api`、事件字段用例）与 api 事件/OpenAPI 定向 4 项通过；`ruff check app` 通过。
- 前端 `npm run verify` 通过：113 个测试文件 755 项、lint/typecheck/design:check/format:check/build 全绿。
- 8765 已重启加载新代码与新构建：工作台运行日志显示「代理出口」列，旧运行行显示“未知”、非请求事件显示“—”；任务详情请求日志同列同口径。新字段的行形态由后端/前端测试覆盖（真实新运行待下一次采集自然确认），截图在会话记录，未另存。
