# 前端

本目录是唯一前端：React 19 + TypeScript + Vite + Tailwind CSS v4，由 FastAPI 托管 `dist` 构建产物。现行路由为路径式（[ADR 0041](../../docs/adr/0041-前端路由切换为路径式.md)）；旧 Vue、旧原生控制台和 `/next/` 回退已移除，旧 hash 链接由启动兼容脚本重写为路径式路由。

> **开发前先读 [前端开发契约](../../docs/120-前端开发契约.md)**：新页面或新板块先从组件选择表复用 `components/ui`，不得在 `features` 手写表格、选择器或第二套按钮外观。`npm run design:check`（已包含在 `npm run verify`）会拒绝新增原生 `<table>`／`<select>`；现存例外登记在 `design-contract-baseline.json`。契约是默认基线，不是禁止演进：性能、场景或效率确实需要新设计系统、新交互模式或第三方组件时，先给出推荐与取舍并征得用户确认，再更新契约和适配层。

## 页面与路由

| 路由                                                                                                                | 页面                                                           |
| ------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------- |
| `/workbench`、`/workbench/tasks/:nodeId`                                                                            | 任务工作台：任务树、最近运行、运行信息和新建入口；任务节点详情 |
| `/tasks`、`/tasks/:taskId`                                                                                          | Agent 运行记录列表与运行详情                                   |
| `/builds`、`/builds/:buildId`                                                                                       | 构建记录列表与构建详情                                         |
| `/models`、`/models/subscriptions`                                                                                  | 模型配置与订阅用量                                             |
| `/proxies`                                                                                                          | 代理监控（mihomo 实例与代理池）                                |
| `/monitor`                                                                                                          | 监视模块：占用、运行开销与存储                                 |
| `/tools/codec`                                                                                                      | 编解码工作台                                                   |
| `/settings`、`/settings/access`、`/settings/runtime`、`/settings/collection`、`/settings/display`、`/settings/data` | 系统设置各工作区                                               |
| `/settings/trash`                                                                                                   | 回收站                                                         |
| `/login`                                                                                                            | 访问密钥登录页                                                 |

根路径 `/` 重定向到 `/workbench`。各页面功能和边界以对应设计文档与[前端开发契约](../../docs/120-前端开发契约.md)为准。

## 范围

- 桌面端按 1280 主规格、1440 检查宽屏设计；窄屏适配到 768／390／320，触屏目标提升到 40–44px。具体布局与响应式实现遵循现有组件和设计令牌。
- 页面覆盖任务工作台、任务与构建、模型与订阅、代理监控、监视、系统设置、回收站与编解码工具；批次列表、批次详情和站点详情已随批次核心退役删除。
- 真实 Safari、读屏和真实触屏尚未验收；跨浏览器自验范围与未测项见 [ADR 0012](../../docs/adr/0012-前端v2技术栈与设计系统.md) 和[交接与继续](../../docs/15-交接.md)。

## 启动

先准备 Python 3.11+、`uv`、Node.js 24（仓库根 [.nvmrc](../../.nvmrc)）和 npm；后端启动、数据目录和环境依赖见 [app/README.md](../README.md#启动项目)。

开发期（Vite HMR，需 8765 已启动）：

```powershell
cd app/frontend
npm install
npm run dev
```

打开 `http://127.0.0.1:5175/workbench`；Vite 把 `/api` 代理到 `http://127.0.0.1:8765`，写请求会按后端要求对齐 `Host`／`Origin`。需要对着临时后端实例开发时用 `ECOM_API_TARGET` 覆盖代理目标，不要改默认入口 `8765`：

```powershell
$env:ECOM_API_TARGET = "http://127.0.0.1:8899"
npm run dev
```

后端开发实例推荐用 `scripts/serve_dev.py` 管理 8765（见[开发实例与前端热更新](../../docs/50-开发实例与前端热更新.md)）：

```powershell
$data = "/path/to/evidence/workbench"
python scripts/serve_dev.py status
python scripts/serve_dev.py start --db "$data/tasks.db" --out-root "$data/out" --rules-dir "$data/rules"
```

构建时间线默认开启实时思考并把思考写入 trace；需要关闭时在启动后端前设置 `ECOM_BUILD_CAPTURE_REASONING=0`（关闭实时思考）或 `ECOM_BUILD_PERSIST_REASONING=0`（禁止 trace 落盘）。前端改动通常只需 `npm run build` 后刷新 8765；后端代码、启动参数变化或启动时缺少 `frontend/dist` 时才重启服务。

## 校验

```powershell
cd app/frontend
npm run verify
```

- 迭代期按改动文件定向运行测试，例如 `npm test -- src/features/codec/CodecBenchPage.test.tsx`。重型页面可追加 `-t "用例名片段"`。
- 单页提交检查用 `npm run test:changed` 和 lint、design:check、format:check、build。零命中时指定测试文件。
- `npm run verify` 和 CI 依次执行 lint、typecheck、design:check、全量测试、format:check 和 bundle。单独执行 `npm run build` 会先做 typecheck 再调用 bundle。仅在同一轮检查已通过类型检查时直接运行 bundle。
- 全量测试默认最多 4 个 worker（`vite.config.ts` 的 `test.maxWorkers`），可用环境变量 `ECOM_TEST_MAX_WORKERS` 或命令行 `--maxWorkers` 覆盖；不要按本机核数跑满。
- 列表、表格或响应式改动还需在 8765 上运行几何检查并实际查看截图，命令与证据边界见 [app/README.md](../README.md#环境与测试)、[前端开发契约](../../docs/120-前端开发契约.md) 和[测试策略](../../docs/23-测试策略.md#前端测试怎么跑)。

## 设计依据

- [前端开发契约](../../docs/120-前端开发契约.md)
- [前端设计系统与 v2 视觉方向](../../docs/35-前端设计系统与视觉方向.md)
- [ADR 0012：前端 v2 技术栈与设计系统](../../docs/adr/0012-前端v2技术栈与设计系统.md)
- [ADR 0041：前端路由切换为路径式](../../docs/adr/0041-前端路由切换为路径式.md)

## 边界

- 截图、临时账本和其他运行证据不提交到仓库，按根目录 [AGENTS.md](../../AGENTS.md) 与 [experiments/README.md](../../experiments/README.md) 放到仓库外证据库。
- 历史验证记录（含批次时期）见 [verification-history.md](verification-history.md)。
