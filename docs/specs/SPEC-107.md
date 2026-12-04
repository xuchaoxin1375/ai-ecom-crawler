---
title: 配置偏好导出与导入
spec_id: SPEC-107
document_type: spec
status: verified
owner: OpenCode
design: ../106-配置偏好导出与导入设计.md
updated: 2026-12-04
---

# SPEC-107：配置偏好导出与导入

## 目标

把可移植的配置偏好导出为版本化 JSON，并允许在另一台设备上校验后导入。首个重点是构建 Agent 的模型池、默认模型和接入预算；同时覆盖采集计划、预览显示和可选的图片代理。

## 非目标

- 不做整库备份、任务／运行／规则迁移或回收站迁移。
- 不导出访问密钥、会话、LAN／免登录、路径、桌面壳配置或 OpenCode provider 凭据。
- 不导出并发槽位、回收站策略和 `site_rate_policies`。
- 不在导入时自动调用模型、探测 provider 或改写 OpenCode 配置。
- 不做多用户合并、云同步或自动定时同步。
- 不改变现有模型池、采集计划、预览和图片代理页面的编辑语义。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 偏好模块与原子写入 | OpenCode | `app/src/ecom_crawler/preferences.py`、`app/src/ecom_crawler/runtime/store.py`、`app/tests/test_preferences.py` | 访问控制、任务运行、规则执行 | 设计确认 | 导出、校验、备份和原子应用可单测；模型池候选可构造并热替换 |
| T-02 API 与契约 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_web.py`、`app/schemas/openapi.json` | 现有设置接口语义 | T-01 | 四个端点可用；只读拒绝导入；OpenAPI 快照更新 |
| T-03 前端入口与对话框 | OpenCode | `app/frontend/src/features/settings/`、`app/frontend/src/features/builds/ModelSettingsPage.tsx`、`app/frontend/src/features/builds/ModelSettingsPage.test.tsx`、`app/frontend/src/lib/api.ts` | 现有设置表单字段和行为 | T-02 | 设置页与模型页双入口；导出、校验预览、覆盖确认、错误和只读状态可用 |
| T-04 验证与文档 | OpenCode | 本 spec、`docs/106-配置偏好导出与导入设计.md`、`docs/specs/README.md`、`docs/README.md`、`docs/15-交接.md` | 历史验收、正式任务数据 | T-01～T-03 | 后端／前端／契约／文档检查通过；临时账本走查和证据记录完成 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`）由协调者更新。测试使用临时账本，不修改正式账本，不调用真实模型。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 导出文件包含 `schema`、`version`、`exported_at`、`app_version` 和白名单 `sections`；不包含访问密钥、会话、路径、任务数据或 OpenCode 凭据。 |
| AC-02 | MUST | 校验接口拒绝错误 schema、未知版本、缺失选中分区、非法模型池、预算／采集计划／预览／图片代理字段和禁止分区，并返回分区级错误。 |
| AC-03 | MUST | 导入只覆盖选中分区，未选中分区的 `app_settings` 键保持不变；选中分区整体替换；任一分区失败时全部不写。 |
| AC-04 | MUST | 模型池导入后新构建使用新配置；默认模型必须在池中；健康状态重置为未测试；导入过程不发起模型请求。构建服务不可用时模型分区被拒绝。 |
| AC-05 | MUST | 导入前把当前选中分区写入同格式备份；备份失败中止导入；备份可再次导入恢复。 |
| AC-06 | MUST | 系统设置「数据与环境」和模型配置页都有入口；导出可选择分区，导入可校验预览并确认覆盖；只读服务禁用导入、保留导出；1280／390 无页面级横向溢出。 |
| AC-07 | MUST | 后端受影响分组、ruff、前端 lint／typecheck／test／format／build、OpenAPI 快照和文档检查通过；设计、spec 和交接页同步。 |

## 验证

后端：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -k Preferences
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

手工走查使用临时账本或先备份正式账本；导出文件人工核对不含密钥和路径，导入后核对模型配置、采集计划和预览设置，重启后仍生效，再次导入备份恢复。全程不调用模型。

## 证据

- 后端：完整 `all` 810 项（分片 201／195／193／221）通过；`api` 分组 241 项，其中 `test_preferences.py` 15 项覆盖导出白名单、schema／版本／分区校验、模型池与预算、原子写入、备份可再次导入恢复、只读和 API；`ruff check app` 通过。
- 前端：82 个测试文件、499 项通过；`lint`、`typecheck`、`format:check` 和 `build` 通过；新增模型页和设置页入口断言。
- 契约：`app/schemas/openapi.json` 已重新生成，`test_feedback` 快照校验通过。
- 8765 走查：`/settings/data` 显示“配置迁移”卡片，1280／390 无页面级横向溢出；导出文件 823 字节，不含访问密钥或路径；`/models` 的“导入／导出”快捷入口预选模型和预算分区；控制台无项目错误。
- 临时账本 8891：导入模型池、接入预算、采集计划和预览 4 个分区，校验通过、自动备份、配置回读一致；模型池热生效；未调用模型；临时实例已停止。
- 证据在仓库外 `workbench/preferences-transfer-20261204/`。
- 项目方 2026-12-04 验收通过。
- 未覆盖：真实跨设备、目标设备模型不可用提示、图片代理实际导入、只读实例页面走查。
