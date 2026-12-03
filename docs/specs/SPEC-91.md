---
title: 运行详情下载菜单与数据目录打开
spec_id: SPEC-91
document_type: spec
status: verified
owner: OpenCode
design: ../91-运行详情下载菜单设计.md
updated: 2026-12-03
---

# SPEC-91：运行详情下载菜单与数据目录打开

## 目标

把运行详情页的单一导出按钮改成可展开的下载分裂按钮：主体下载 CSV，下拉提供整包 ZIP、原始 JSONL、运行摘要、本次运行规则和本机数据目录入口；远程访问仍可复制目录路径。

## 非目标

- 不改变工作台工具栏、右侧运行列表、任务详情「导出任务结果」等其他下载入口。
- 不改变 ZIP 白名单、运行产物目录结构、清理策略、任务状态机或规则版本模型。
- 不在本轮为发现型运行即时生成新的网址清单口径；只读取已有 `urls.csv`。
- 不实现远程桌面、目录浏览、单文件选择或浏览器端本地文件访问。
- 不把规则 YAML、原始 JSONL 或运行摘要加入整包 ZIP。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 设计与规格 | OpenCode | `docs/91-运行详情下载菜单设计.md`、`docs/adr/0042-运行数据目录打开与下载拆分.md`、`docs/specs/SPEC-91.md`、`docs/specs/README.md`、`docs/README.md` | 其他历史设计 | 无 | 设计写清交互、接口、错误和本机边界；ADR 与规格可查 |
| T-02 下载接口 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_web.py` | 现有 ZIP 白名单、任务状态机、运行目录结构 | T-01 | `GET /api/tasks/{id}/download/{csv|jsonl|summary}` 按类型返回附件；CSV 文件优先、JSONL 回退、清理和发现型分支有测试；文件名含站点域名与运行开始时间 |
| T-03 数据目录接口 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_web.py` | 访问密钥、只读中间件、任务路径校验 | T-01 | `GET /data-directory` 返回路径与可打开原因；`POST /open-directory` 仅回环、目录存在且平台支持时启动；远程和缺失分支有测试 |
| T-04 前端分裂按钮 | OpenCode | `app/frontend/src/features/tasks/RunDownloadActions.tsx`、`app/frontend/src/features/tasks/TaskDetailPage.tsx`、`app/frontend/src/lib/api.ts`、`app/frontend/src/lib/clipboard.ts` | 工作台下载入口、任务控制逻辑 | T-02、T-03 | 主按钮 CSV／URL CSV／摘要语义正确；六类菜单项、Toast、只读和远程禁用可用；下载回退名与服务端前缀一致；不改变运行控制主操作 |
| T-05 测试与契约 | OpenCode | `app/frontend/src/features/tasks/RunDownloadActions.test.tsx`、`app/frontend/src/features/tasks/TaskDetailPage.test.tsx`、`app/schemas/openapi.json` | 其他页面测试 | T-02～T-04 | 前端全量测试、lint、typecheck、format、build 通过；后后端 `api` 与 `ruff` 通过；OpenAPI 快照重生成 |
| T-06 文档与交接 | OpenCode | `app/README.md`、`docs/15-交接.md`、本 spec | 历史归档 | T-04、T-05 | API 与入口说明同步；交接记录实现、验证和未覆盖项 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）由协调者更新。本切片不创建真实运行、不调用模型、不修改真实采集数据。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 运行详情终态且主操作不是「新建运行」时，页头显示「下载 CSV | ▾」分裂按钮；产品运行下载 `products.csv`，发现型运行标签为「下载 URL CSV」并读取 `urls.csv`。 |
| AC-02 | MUST | 下拉菜单包含整包下载 ZIP、下载原始采集数据 JSONL、下载运行摘要 JSON、下载本次运行规则 YAML、打开运行数据目录和复制数据目录路径；发现型运行不显示商品 JSONL；结果已清理时原始数据禁用且主按钮改为下载运行摘要。 |
| AC-03 | MUST | 下载通过 `fetch` + Blob 完成，失败时以 Toast 显示 API 原因，不把页面导航到错误 JSON；结果已清理、运行中摘要、文件缺失、规则缺失、恢复导出未完成和发现型 JSONL 都有明确错误。 |
| AC-04 | MUST | `GET /data-directory` 返回任务运行目录的绝对路径、存在性、可打开性和原因；`POST /open-directory` 只接受回环客户端，目录必须存在且平台支持启动器，路径由任务编号推导并保持父子校验。 |
| AC-05 | MUST | 只读服务下打开目录菜单项禁用并显示原因；局域网或非本机页面禁用打开并提示复制路径；复制路径始终可用。 |
| AC-06 | MUST | 后端 `api` 分组和 `ruff`、前端全量测试／lint／typecheck／format／build、OpenAPI 快照和文档链接检查通过。 |
| AC-07 | MUST | 8765 实际入口在 1280 和 390 宽度下走查：分裂按钮、菜单、Toast、CSV 下载、目录打开和只读/远程提示无页面级横向溢出；控制台无项目错误。 |
| AC-08 | MUST | 下载文件名包含站点域名与运行开始时间（UTC，`YYYYMMDD-HHmmssZ`），同一运行的 CSV、JSONL、摘要、规则和整包共用前缀；服务端 `Content-Disposition` 与前端回退名一致，扩展名正确。 |

## 验证

后端：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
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

契约与文档：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tools/export_openapi.py
python scripts/check_docs_links.py --require-tracked
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

真实入口：

- 8765 重启后打开 `http://127.0.0.1:8765/tasks/<终态运行>`，确认页头分裂按钮和下拉菜单。
- 点击主体下载 CSV，确认 Toast 和浏览器下载；点击整包、原始数据、摘要和规则入口，确认文件名与内容，文件名应带站点域名和 `YYYYMMDD-HHmmssZ` 运行时间前缀。
- 点击「打开运行数据目录」，确认服务器主机弹出文件管理器并显示 Toast；关闭菜单后远程分支由单元测试覆盖。
- 390 宽度确认分裂按钮和菜单不产生页面级横向溢出。

## 证据

- 设计：[91-运行详情下载菜单设计.md](../91-运行详情下载菜单设计.md)。
- 决策：[ADR 0042](../adr/0042-运行数据目录打开与下载拆分.md)。
- 后端：`api` 分组 220 项、`ruff` 通过；新增测试覆盖 CSV 文件、JSONL 回退、结果清理、发现型 CSV／JSONL、目录本机/远程分支和下载文件名。
- 前端：441 项测试、lint、typecheck、format、build 通过；新增 `RunDownloadActions` 测试和运行详情下载菜单断言，覆盖服务端文件名与前端回退名。
- 真实入口：8765 重启后使用 `web-d8ac108a2eed` 走查 1280／390；CSV、摘要、JSONL 和 ZIP 返回 200，文件名带 `familidoo.fr-` 与 UTC 运行时间前缀；目录查询返回可打开，打开目录返回 `opened=true`，页面 Toast 正常。OpenAPI 快照已重生成。
- 未覆盖：真实局域网设备访问、Linux/macOS 文件管理器、只读服务页面点击打开目录；由单元测试或代码分支覆盖，不作为已实测。
- 验收：项目方 2026-12-03 确认运行详情下载菜单、数据目录入口和站点域名／运行时间文件命名通过。

## 风险与回滚

- 运行中从 `products.jsonl` 生成 CSV 会在内存中渲染全部记录；当前单机试点规模可接受，后续大运行再改流式。
- 目录打开依赖宿主桌面环境；无桌面或缺少 `xdg-open` 时返回 501，用户可复制路径。
- 前端用 `window.location.hostname` 预判本机，特殊本地域名可能被误判为远程；服务端仍以客户端回环地址做最终判断。
- 远程分支未在真实局域网上走查；不能把单元测试通过写成已实测。
- 回滚：移除新增路由、前端菜单项和 API 帮助函数，恢复单一导出按钮；数据库和运行产物无需迁移。
