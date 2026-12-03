---
title: 前端路径式路由切换
spec_id: SPEC-90
document_type: spec
status: verified
owner: OpenCode
design: ../adr/0041-前端路由切换为路径式.md
updated: 2026-12-03
---

# SPEC-90：前端路径式路由切换

## 目标

把前端页面路由从 hash 模式切换为路径式，保留 Web／LAN 与 Electron（本地 FastAPI URL）共用；路径深链接可直接打开和刷新，旧 `#/...` 链接仍可重写；同时修复当前 hash 模式下“跳到主要内容”进入 NotFound 的可访问性缺陷。

## 非目标

- 不改变 API、SSE、账本、任务状态、构建流程或认证凭据。
- 不实现 Electron 打包、`file://` 加载、自定义协议或 OS 深链接协议。
- 不做服务端未登录 302，不做 hash／路径双模式配置开关。
- 不做子路径部署；当前仍是根路径部署。
- 不重写历史验收记录中的当时地址。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 决策与规格 | OpenCode | `docs/adr/0041-前端路由切换为路径式.md`、`docs/specs/SPEC-90.md`、`docs/specs/README.md`、`docs/README.md`、`docs/adr/0008-前端技术栈与本地Web形态.md`、`docs/adr/0009-批次工作台前端技术栈.md`、`docs/adr/0012-前端v2技术栈与设计系统.md` | 其他 ADR、业务口径 | 无 | ADR 记录讨论与 Electron 约束；旧 ADR 标注 hash 部分被取代；规格索引可查 |
| T-02 跳过导航缺陷 | OpenCode | `app/frontend/src/app/AppShell.tsx`、`app/frontend/src/app/AppShell.test.tsx` | 侧栏、导航结构、其他页面 | 无 | 点击“跳到主要内容”聚焦 `main`，不改变路由；测试通过 |
| T-03 服务端 fallback 与认证边界 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_web.py` | API 业务、SSE、账本、导出 | T-01 | 路径深链接返回 SPA 壳；`/api/*` 仍 401／JSON 404；`/assets/*` 不被吞；`/next/*` 返回 404；api 测试与 ruff 通过 |
| T-04 前端路径式路由 | OpenCode | `app/frontend/src/app/router.tsx`、`app/frontend/src/lib/api.ts`、`app/frontend/src/features/settings/AccessSettingsPage.tsx`、`app/frontend/src/app/AppShell.tsx`、`app/frontend/index.html`、`app/frontend/src/features/auth/LoginPage.tsx`（仅兼容解析） | 页面业务、API 类型、设计系统 | T-03 | 使用 `createBrowserRouter`；401／登出跳路径登录；站内链接为 `<Link>`；旧 `#/...` 重写；favicon 绝对路径；测试与 build 通过 |
| T-05 测试与脚本 | OpenCode | `app/tests/frontend_smoke.py`、`scripts/check_frontend_shell.py`、`app/frontend/src/app/AppShell.test.tsx` | 其他测试基础设施 | T-03、T-04 | 冒烟和页面外壳检查改用路径 URL；关键回归测试通过 |
| T-06 文档与入口 | OpenCode | `docs/35-前端设计系统与视觉方向.md`、`docs/43-访问密钥登录与会话认证设计.md`、`docs/42-系统设置页设计.md`、`docs/23-测试策略.md`、`docs/26-D08任务服务与界面设计.md`、`docs/37-构建Agent-Harness集成与使用说明.md`、`docs/50-开发实例与前端热更新.md`、`docs/54-开发模式本机免登录设计.md`、`docs/30-经验教训.md`、`docs/10-实施路线与交接.md`、`docs/15-交接.md`、`docs/21-开工前检查清单.md`、`docs/specs/SPEC-89.md`、`README.md`、`AGENTS.md`、`app/README.md`、`app/frontend/README.md` | 历史归档、experiments、旧实现 | T-04 | 现行入口改为路径式；历史 hash 地址保留并注明；文档链接与导出通过 |
| T-07 验证与证据 | OpenCode | 本 spec、`docs/15-交接.md` | 生产数据 | T-02～T-06 | 自动检查、8765 走查、Electron 等价加载和证据记录完成；状态改为 implemented |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）由协调者更新；本切片不修改数据库、任务、规则或真实采集数据。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | `/workbench`、`/tasks/<id>`、`/builds/<id>`、`/models`、`/settings`、`/login` 等路径直接打开和刷新时返回 SPA 壳；旧 `#/...` 链接启动后重写为对应路径。 |
| AC-02 | MUST | `GET`／`HEAD` 非 `/api/*` 的 SPA 壳和静态资源不要求会话；`/api/*` 仍要求会话或 Basic；未知 `/api/*` 在已认证时是 JSON 404，不能被 HTML 200 吞掉；`/assets/*` 不进入 fallback；`/favicon.ico` 和 `/next/*` 不返回 HTML。 |
| AC-03 | MUST | 未登录直接打开深链接时先加载 SPA 壳，API 401 后跳到 `/login?next=<pathname+search>`；登录成功回到原路径；登出回到 `/login`；登录页拒绝外部 URL 和 `//`，并兼容旧 `#/...` next。 |
| AC-04 | MUST | 点击“跳到主要内容”聚焦 `main`，URL 保持当前页面路径，不进入 NotFound；hash 路由时代该缺陷有可复现记录。 |
| AC-05 | MUST | 站内导航使用 `<Link>`，不产生整页刷新；浏览器后退／前进和刷新保持页面路径；`index.html` favicon 使用 `/favicon.svg`。 |
| AC-06 | MUST | 后端 `api` 分组与 `ruff`、前端全量测试／lint／typecheck／format／build、文档链接与导出通过；8765 实际入口和 Electron 等价本地 URL 加载通过；控制台无项目错误。 |
| AC-07 | MUST | Electron 继续通过本地 FastAPI URL 加载；`file://`、自定义协议和 OS 深链接不在本切片验收范围，记录为未覆盖。 |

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

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/check_examples.py
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

真实入口与 Electron 等价：

- 8765 重启后打开 `http://127.0.0.1:8765/workbench`、`/tasks/<id>`、`/builds/<id>`、`/settings`、`/login`，刷新不 404。
- 打开旧 `http://127.0.0.1:8765/#/workbench`，应重写到 `/workbench`。
- `/api/does-not-exist` 在已认证时返回 JSON 404；`/assets/*` 200；`/favicon.ico` 不返回 HTML；`/next`、`/next/`、`/next/favicon.svg` 返回 404。
- 用真实浏览器键盘聚焦“跳到主要内容”并激活，焦点落 `main`，URL 不变。
- 用本地 `http://127.0.0.1:8765` 模拟 Electron 的 `loadURL`；不覆盖 `file://`、自定义协议和 OS 深链接。

## 证据

- 决策：[ADR 0041](../adr/0041-前端路由切换为路径式.md)。
- 实现提交：本轮路径式路由提交（`exp/framework-compare`）。
- 后端：`api` 分组 214 项通过，`ruff check app` 通过；新增测试覆盖路径深链接、未知 API JSON 404、静态资源、未登录公开壳、`/next` 404 和无构建时的 503。
- 前端：432 项测试、lint、typecheck、format、build 通过；`AppShell` 测试覆盖跳过导航聚焦主内容且不改变路由；登录回跳代码改为 `/login?next=<pathname+search>`。
- 8765／Electron 等价：8765 重启后 `/workbench`、`/tasks`、`/settings/runtime` 正常；旧 `/#/workbench` 重写为 `/workbench`；`/next`、`/next/`、`/next/favicon.svg`、`/legacy`、`/batch/` 404；`/api`、`/api/does-not-exist` JSON 404；`/assets/*`、`/favicon.svg` 200；控制台无项目错误；页面外壳检查 1280／390 通过；用本地 URL 模拟 Electron `loadURL`。临时 8891 令牌实例验证未登录打开 `/settings` 跳到 `/login?next=%2Fsettings`，登录成功后回到 `/settings`，验证后已停止并清理。
- 独立浏览器冒烟 `frontend_smoke.py` 全流程通过：路径入口、当前导航、新建单个任务弹窗、启动前确认、运行完成、两件有效商品零失败和 ZIP 导出。真实 Electron 和子路径部署未测。
- CI：`app` 工作流在 `d931da3`、`ee4bdc3` 上通过，`docs` 工作流在 `d931da3`、`70da9b4`、`ee4bdc3` 上通过（`ee4bdc3` 的 app run 47063613661）。
- 项目方验收：2026-12-03 验收通过。实际 Electron 未完成的项目作为后续验证缺口保留，不回写成已测。

## 风险与回滚

- 公开壳策略扩大后，未来任何非 `/api` 数据端点都会绕过认证；数据接口必须继续放在 `/api/*`，由测试守住。
- catch-all 若排在 `/api` 或 `/assets` 之前会吞掉 API／静态资源；实现必须放在最后，并覆盖未知 API、缺失资源和 favicon 的负向测试。
- 旧 `#/...` 兼容脚本依赖 JavaScript；禁用脚本或 CSP 阻止内联脚本时旧链接不会重写。
- 子路径部署需要 `base`／`basename`；当前根路径不涉及。
- 回退：恢复 `createHashRouter`、移除 fallback 和兼容脚本，恢复 `_is_public_static` 的公开路径集合；API、SSE、账本无迁移。
