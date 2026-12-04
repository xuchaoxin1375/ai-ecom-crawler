---
title: 运行日志与启动诊断
spec_id: SPEC-108
document_type: spec
status: verified
owner: OpenCode
design: ../107-运行日志与启动诊断设计.md
updated: 2026-12-04
---

# SPEC-108：运行日志与启动诊断

## 目标

补齐服务运行期的可追溯基础：应用日志和访问日志落盘并轮转，启动过程有结构化记录，构建 harness 原始输出按构建保存，诊断包可一键导出。现有任务事件、请求日志、构建 trace 和效率报告保持不变。

## 非目标

- 不做跨运行趋势、异常检测、告警、外部日志平台或 AI 根因分析。
- 不改变任务状态、计数、验证、规则、采集和导出语义。
- 不打包数据库、规则包、商品 CSV、页面存档、浏览器 profile、Cookie 或请求头。
- 不自动清理历史任务事件或构建工作区。
- 不要求新增第三方依赖。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 日志基础 | OpenCode | `app/src/ecom_crawler/runtime/logging_setup.py`、`app/src/ecom_crawler/runtime/redaction.py`、`app/src/ecom_crawler/harness/trace.py`、`app/tests/test_logging_setup.py`、`app/tests/run.py` | 任务状态、采集、规则 | 设计确认 | 应用／访问日志落盘、轮转、UTC 时间戳、run_id、脱敏和关闭可单测；root 与 uvicorn logger 不重复输出 |
| T-02 CLI 与启动记录 | OpenCode | `app/src/ecom_crawler/cli.py`、`app/src/ecom_crawler/web/app.py`、`app/tests/test_web.py` | 现有认证和写接口语义 | T-01 | `--log-dir`、`--log-level`、`--no-access-log` 可用；`startup.ndjson` 记录 starting／started／failed／stopped；日志失败不阻断启动 |
| T-03 serve_dev 失败记录 | OpenCode | `scripts/serve_dev.py` | 端口和实例管理语义 | T-02 | 启动日志轮转、启动标记、`last_failure`、失败事件文件、`status` 展示和成功清理可验证 |
| T-04 harness 日志 | OpenCode | `app/src/ecom_crawler/harness/opencode.py`、`app/src/ecom_crawler/harness/adapter.py`、`app/src/ecom_crawler/builds.py`、`app/src/ecom_crawler/web/app.py`、`app/tests/test_harness.py`、`app/tests/test_builds.py` | 构建状态、验证和会话语义 | T-01 | 每个构建写 `logs/opencode.log`，带时间戳、脱敏和轮转；构建详情可下载；写入失败不改变构建结果 |
| T-05 诊断包 | OpenCode | `app/src/ecom_crawler/runtime/diagnostics.py`、`app/src/ecom_crawler/web/app.py`、`app/tests/test_diagnostics.py`、`app/tests/run.py`、`app/schemas/openapi.json` | 现有导出、偏好和系统接口语义 | T-01、T-02 | `GET /api/system/diagnostics` 返回 zip；全局包、可选任务／构建证据、大小上限、截断标记和脱敏可单测 |
| T-06 前端入口 | OpenCode | `app/frontend/src/lib/api.ts`、`app/frontend/src/features/settings/DataSettingsPage.tsx`、`app/frontend/src/features/settings/SettingsPages.test.tsx`、`app/frontend/src/features/builds/BuildDetailPage.tsx`、`app/frontend/src/features/builds/BuildDetailPage.test.tsx` | 现有设置表单和构建控制语义 | T-04、T-05 | 设置页可下载诊断包并显示日志目录；构建详情可下载 harness 日志；只读、失败和 1280／390 状态可用 |
| T-07 验证与文档 | OpenCode | 本 spec、`docs/107-运行日志与启动诊断设计.md`、`docs/specs/README.md`、`docs/README.md`、`docs/94-部署与迁移指南.md`、`docs/15-交接.md` | 历史验收和正式任务数据 | T-01～T-06 | 后端／前端／契约／文档检查通过；8765 走查和临时失败演练完成 |

共享文件由协调者更新；测试使用临时目录和临时账本，不修改正式账本，不调用真实模型，不创建真实采集任务。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 启动后生成 `app.log`、`access.log`、`startup.ndjson`；应用日志包含启动、就绪、关闭和异常；访问日志带 ISO 时间戳；文件按约定大小轮转。 |
| AC-02 | MUST | `--log-dir`、`--log-level`、`--no-access-log` 和对应环境变量生效；日志目录不可写时只警告并继续启动；日志格式带 `run_id` 和 UTC 时间。 |
| AC-03 | MUST | `startup.ndjson` 记录 `starting`、`started`、`failed`、`stopped`；失败记录包含阶段、错误类型、错误摘要和有界回溯；启动成功后 `/api/health` 正常。 |
| AC-04 | MUST | `serve_dev start` 轮转进程日志，失败时写 `last_failure` 和失败事件文件，`status` 显示上次失败；成功启动清除上次失败；现有 `start`／`stop`／`restart`／`prune` 语义不变。 |
| AC-05 | MUST | 每个构建在 `workspace/logs/opencode.log` 写 harness 输出，带时间戳、脱敏和轮转；构建详情可下载；日志路径缺失或写入失败不改变构建状态、验证或结果。 |
| AC-06 | MUST | `GET /api/system/diagnostics` 返回 zip，固定包含 manifest、health、system、应用／访问／启动日志和 README；指定任务或构建时加入对应证据；单文件 2 MiB、整包 20 MiB 上限；超限有 `truncated`／`omitted`；不包含密钥、数据库、规则、商品 CSV 或浏览器 profile。 |
| AC-07 | MUST | 设置页有诊断包入口并显示日志目录；构建详情有 harness 日志入口；只读服务仍可下载诊断包；1280／390 无页面级横向溢出。 |
| AC-08 | MUST | OpenAPI 快照、文档链接、文档导出、后端受影响分组和 ruff、前端 lint／typecheck／test／format／build 通过。 |
| AC-09 | SHOULD | `serve_dev` 失败事件文件保留最近记录，诊断包可收集 `ECOM_SERVE_LOG` 指向的进程日志尾部。 |

## 验证

后端：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -k Diagnostics
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -k Harness
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py quick
python -m uv run --project app --extra dev --frozen ruff check app
```

前端：

```powershell
cd app/frontend
npm run lint
npm run typecheck
npm test
npm run format:check
npm run build
```

契约与文档：

```powershell
python -m uv run --project app python app/tools/export_openapi.py
python scripts/check_docs_links.py --require-tracked
python scripts/check_examples.py
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

手工走查：

- 重启 8765，检查 `logs/app.log`、`logs/access.log`、`logs/startup.ndjson` 和 `serve_dev status`。
- 用临时端口和临时账本制造一次端口占用或无效参数启动失败，确认 `startup.ndjson` 或失败事件、`status` 和日志尾部可读；演练后清理临时实例。
- 在设置页下载全局诊断包，检查 zip 条目和 manifest；用临时任务／构建 ID 检查可选证据；确认不含密钥、Cookie、数据库或商品 CSV。
- 打开一个已有构建详情，检查 harness 日志入口的可用和不可用状态；没有新构建时用单元测试覆盖落盘和轮转。
- 1280／390 检查设置页和构建详情无页面级横向溢出，控制台无项目错误。

## 证据

- 后端：完整 `all` 823 项（分片 204／201／206／212）通过；`api` 分组 246 项（含 `test_diagnostics.py` 4 项和任务规则候选回归 1 项）、`build` 分组 153 项（含 harness 日志落盘、轮转和构建详情下载接口）、`quick` 48 项和 `ruff check app` 通过。
- 前端：82 个测试文件、501 项通过；`lint`、`typecheck`、`format:check`、`build` 通过；设置页诊断包、任务详情下载菜单、构建详情诊断包和 harness 日志按钮有断言。
- 契约：`app/schemas/openapi.json` 已重新生成。
- 8765：重启后生成 `app.log`、`access.log`、`startup.ndjson`；设置页下载诊断包成功，包含 manifest／health／system／identity／日志／进程日志尾部，不含数据库和商品 CSV；任务 `web-d8ac108a2eed` 和构建 `build-39669c12c7c8` 的诊断包分别包含任务过程证据和构建 trace／效率报告，不含商品 CSV；1280／390 无页面级横向溢出；旧构建正确显示 `harness_log_available=false`。
- 启动失败演练：临时 8896 使用目录作为 `--db`，应用 `startup.ndjson` 记录 `failed`（`OperationalError`、阶段、回溯），`serve_dev` 写失败事件和 `last_failure`，`status` 可读；临时实例已停止。
- 新日志在 8765 走查中暴露并修复任务规则接口 `needs_update` 的 `AttributeError`（候选 payload 为 dict），新增候选版本 API 回归用例；修复后完整 `all` 823 项通过。
- 临时 8898 验证日志目录、应用／访问日志和诊断包；临时实例已停止并清理。
- 未覆盖：真实新构建的 harness 日志 UI 下载（现有构建早于本功能）、真实模型构建、外部服务管理器重定向和跨平台路径差异。
- 运行产物和临时证据不提交仓库。
- 项目方 2026-12-04 验收通过。
