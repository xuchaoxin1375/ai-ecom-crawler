# 生产应用（app/）

**AI 建规则、平台管规则运行的生产应用**：构建期由 AI 分析站点、生成、验证和修复规则；运行期由确定性执行器按固定规则版本采集；本目录提供本地 Web 工作台、任务账本、执行器和导出 CLI。当前状态、验收与下一步以[交接与继续](../docs/15-交接.md)和[规格索引](../docs/specs/README.md)为准。

> 2026-12-02 批次核心退役：`batches`、`batch_sites`、`batch_id`、`/api/batches/*` 和隐藏接入批次已从代码、数据库与现行工作台删除；任务只归属任务树节点。历史批次设计与验收记录保留在 `docs/45`、`docs/48`、`docs/58` 等文档中，仅作背景。

**文档导航**：[边界](#边界) · [能力范围](#能力范围) · [布局](#布局) · [环境与测试](#环境与测试) · [启动项目](#启动项目) · [文档分流](#文档分流) · [已知限制](#已知限制)

本文是开发与运行入口：安装、测试、启动和文档分流。开发实例、运维操作、CLI、运行时、接口与数据契约细节见 [reference.md](reference.md)；业务口径以 [docs/](../docs/README.md) 为唯一入口。

## 边界

- `docs/` 是业务口径与验收的唯一入口；`app/` 不复制业务规则，只提供机器可执行的投影。
- `experiments/` 是实验与原型，不作为生产代码；本目录从原型的契约结论重建，不复制站点证据或任务数据库。
- `app/` 不进入 `scripts/export_docs.py` 的文档包；文档导出仍只包含 `docs/`。
- 生产代码最终闭源；第三方依赖保留各自许可证。

## 能力范围

应用当前覆盖以下能力；各切片的实现、验收和未闭合边界以[交接与继续](../docs/15-交接.md)与[规格索引](../docs/specs/README.md)为准。

- **数据与导出**：候选商品规范化、9 列业务 CSV、`task-result.json`、`records.jsonl`、排除／失败诊断，以及 `validate`／`export`。
- **采集运行时**：声明式规则与静态、浏览器、hybrid 采集；`load_more`／`infinite_scroll` 追加型列表；SQLite 任务账本、任务租约、资源登记回收、单机控制面和 browser/hybrid 槽位上限。
- **构建 Agent**：OpenCode harness 适配、构建队列与跨重启会话恢复、实时时间线／继续对话、验证失败自动修复、候选规则激活、依赖请求桥和构建 trace。
- **Web 与界面**：FastAPI 本地服务与 React 前端；覆盖任务树与运行、任务／构建详情、模型与订阅、代理监控、监视、系统设置、回收站和编解码工具；运行期不逐页调用模型。
- **运行支持**：只读实例、访问密钥与局域网访问、运行日志和诊断包、结构化探测脚本、备份恢复、内容重置和 OpenAPI 快照。

## 布局

- `src/ecom_crawler/`：应用代码；`runtime/`、`executor/` 为规则解析、执行器、浏览器 fetcher 与资源回收；`web/` 为 FastAPI 服务、Web API 与监视路由；`harness/` 为构建 Agent 适配；`proxy/`、`subscriptions/`、`manual/` 分别为代理、订阅和人工采集领域模块。
- `frontend/`：React 19 + TypeScript + Vite + Tailwind v4 的唯一前端，页面与路由见 [frontend/README.md](frontend/README.md)；构建产物由 FastAPI 在 `/` 托管。
- `schemas/`：OpenAPI 快照和候选输入、内部记录、任务结果的 JSON Schema。
- `tests/`：T1 契约／单元测试和本地 fixture 集成测试，不依赖外部网络；运行入口为 `app/tests/run.py`。
- `pyproject.toml`、`uv.lock`：独立应用依赖、入口和锁文件。

## 环境与测试

从仓库根目录运行。先准备 Python 3.13.x 和 `uv`。首次运行、切换 Python 或锁文件变化后执行以下命令。

```powershell
python -m uv sync --project app --extra dev --frozen
```

后端测试入口（分组、并行和覆盖规则见[测试策略](../docs/23-测试策略.md)）：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -k test_rename_move_and_dissolve_nodes
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -k test_workbench. --jobs 4 -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -k test_build_id_includes_the_site_slug
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py all -q
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
```

- 不带参数时运行基础契约快跑组；涉及任务或工作台接口时先用 `api -k` 筛选，构建或运行时按改动选择组和用例；`all` 用于按需 CI 和完整回归，本地默认按改动范围选组，按[跨分组例外](../docs/23-测试策略.md#后端测试怎么跑)时补跑。
- `jsonschema` 和 `ruff` 是开发依赖；缺少 `jsonschema` 时测试会失败而不会跳过。`all` 默认按 CPU 选择 2～4 个 worker，`--jobs N` 可覆盖，`--jobs 1` 回退串行。日常分组和带 `-k` 的筛选默认串行，重型模块可显式指定 `--jobs 4`。大模块分片优先使用 `app/tests/test-timings.json` 的逐用例耗时。
- 浏览器采集还需要 Chromium：`python -m uv run --project app --extra dev --frozen --no-sync python -m patchright install chromium`；`real_chrome: true` 时使用系统 Chrome／Edge，不依赖 Patchright 下载。
- 进程级恢复演练是独立入口，不进入默认测试发现，使用临时账本和回环 fixture，证据目录不要放入仓库：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/recovery_drill.py all --root /path/to/recovery-evidence
```

前端测试分层运行（`app/frontend`，完整命令见 [frontend/README.md](frontend/README.md#校验)）：

```powershell
npm test -- src/features/codec/CodecBenchPage.test.tsx
# 单页改动收口，配合静态检查和 build
npm run test:changed
# 需全量时改用下列一条命令
npm run verify
```

全量测试默认最多 4 个 worker（`vite.config.ts` 的 `test.maxWorkers`），可用环境变量 `ECOM_TEST_MAX_WORKERS` 或命令行 `--maxWorkers` 覆盖。列表、表格或响应式改动还需在用户实际入口 `8765` 上运行几何检查并实际查看截图：

```powershell
python -X utf8 -m uv run --project app --extra dev --frozen python scripts/check_ui_geometry.py --base-url http://127.0.0.1:8765 --require-tables --screenshot-dir /path/to/evidence/geometry
```

脚本只做几何检查，不能替代截图审阅；视觉验收要求见[前端开发契约](../docs/120-前端开发契约.md)。

## 启动项目

完整部署、依赖版本、升级、跨机器迁移、回滚和 Electron 打包边界见[部署与迁移指南](../docs/94-部署与迁移指南.md)；本节保留开发机最短启动路径。

前置：

- 开发和 CI 只验证 Python 3.13.x，由 `.python-version` 指定。包安装下限保留为 3.11。本项目命令统一用 `python -m uv`，不假设 `uv` 在 PATH。
- 前端构建需要 Node.js 24（以仓库根 [.nvmrc](../.nvmrc) 为准）和 npm；`frontend/dist` 不提交，缺失时 `/` 返回 503 `UI_NOT_BUILT`。
- 浏览器采集需要 Chromium（安装命令见上）；只跑静态规则时可暂不安装。
- AI 构建还需要 OpenCode 和模型提供方配置，模型调用、代理和服务器成本另计；只运行已有规则、查看记录和导出时不需要 OpenCode。应用账本不保存模型提供方的 API Key。

首次或前端代码变更后构建前端：

```powershell
cd app/frontend
npm install
npm run build
cd ../..
```

创建账本与输出目录并启动本地服务（数据放仓库外，把路径换成本机证据库下的目录）：

```powershell
$data = "/path/to/evidence/workbench"
New-Item -ItemType Directory -Force -Path $data, "$data/out", "$data/rules" | Out-Null
python -m uv run --project app ecom-crawler serve --db "$data/tasks.db" --out-root "$data/out" --rules-dir "$data/rules" --port 8765
```

- 服务默认绑定 `127.0.0.1:8765`，端口固定使用 `8765`，不要为绕开占用换端口；`--db`、`--out-root` 必填，`--rules-dir` 用于规则匹配、任务创建和站点构建。停止用 `Ctrl+C`；重启前先停旧实例。
- 打开 `http://127.0.0.1:8765/workbench`；任务页 `/tasks`、构建记录 `/builds`、模型配置 `/models`、订阅用量 `/models/subscriptions`、代理监控 `/proxies`、监视 `/monitor`、编解码工作台 `/tools/codec`、系统设置 `/settings`。完整路由与页面范围见 [frontend/README.md](frontend/README.md#页面与路由)。
- 开发期频繁登录不便时可按[访问密钥与本地开发免登录](../docs/54-开发模式本机免登录设计.md)配置 `--dev-no-auth`；局域网访问必须提供访问密钥，步骤与安全边界见[局域网访问](reference.md#局域网访问)和[部署与迁移指南](../docs/94-部署与迁移指南.md#局域网访问)。

### 开发实例与前端热更新

开发期用 `scripts/serve_dev.py` 管理 8765，避免每个 agent 另开端口并留下旧实例；完整参数、日志与重启语义见 [reference.md](reference.md#开发实例与前端热更新)与[开发实例与前端热更新](../docs/50-开发实例与前端热更新.md)。

```powershell
python scripts/serve_dev.py status
python scripts/serve_dev.py start --db "$data/tasks.db" --out-root "$data/out" --rules-dir "$data/rules"
python scripts/serve_dev.py restart
python scripts/serve_dev.py stop
```

- 前端日常迭代用 Vite HMR：在 `app/frontend` 运行 `npm run dev`，打开 `http://127.0.0.1:5175/workbench`；Vite 默认把 `/api` 代理到 `http://127.0.0.1:8765`，临时后端用 `ECOM_API_TARGET` 覆盖。
- 验证构建产物时执行 `npm run build` 后刷新 8765；只有后端代码、启动参数变化或启动时 `frontend/dist` 未构建/挂载时才重启服务。计划内重启先暂停运行并等 `PAUSED`，直接重启按崩溃恢复回到 `QUEUED`。
- 运行日志、启动诊断、诊断包、结构化探测、备份恢复、内容重置、局域网访问、系统设置和代理监控的详细命令与边界见 [reference.md](reference.md) 的对应章节。

## 文档分流

| 需要 | 入口 |
| --- | --- |
| 部署、升级、跨机器迁移、回滚、备份恢复、局域网访问与访问密钥 | [部署与迁移指南](../docs/94-部署与迁移指南.md)；操作细节见 [reference.md](reference.md#备份与恢复任务交付)、[局域网访问](reference.md#局域网访问) |
| 开发实例管理、Vite 热更新与重启语义 | [开发实例与前端热更新](../docs/50-开发实例与前端热更新.md)、[reference.md](reference.md#开发实例与前端热更新) |
| 后端测试分组、前端测试与分层执行 | [测试策略](../docs/23-测试策略.md)、[frontend/README.md](frontend/README.md#校验) |
| 运行日志、启动失败与诊断包 | [运行日志与启动诊断设计](../docs/107-运行日志与启动诊断设计.md)、[reference.md](reference.md#日志与诊断) |
| 代理监控、出口控制、健康门禁与离线 mihomo 启动 | [代理监控与出口控制设计](../docs/124-代理监控与出口控制设计.md)、[代理健康检查与 mihomo 启动设计](../docs/132-代理健康检查与mihomo启动设计.md)、[reference.md](reference.md#代理监控) |
| 规则运行时、构建 Agent、Harness、控制面、租约与接口 | [reference.md](reference.md)、[采集规则与任务运行时](../docs/19-采集规则与任务运行时.md)、[构建 Agent Harness 集成与使用说明](../docs/37-构建Agent-Harness集成与使用说明.md) |
| 输入输出契约、任务状态与数据标准 | [reference.md](reference.md#输入契约)、[数据标准与导出](../docs/02-数据标准与导出.md)、[任务状态与计数契约](../docs/09-任务状态与计数契约.md) |
| 前端页面、路由与开发契约 | [frontend/README.md](frontend/README.md)、[前端开发契约](../docs/120-前端开发契约.md) |
| 当前状态、活跃规格与验收历史 | [交接与继续](../docs/15-交接.md)、[规格索引](../docs/specs/README.md)、[交接归档](../docs/15-交接-归档.md) |

## 已知限制

- 当前定位是单机、单用户受控试点；Windows 已实测，Linux／WSL2 是目标环境，完整部署未实测。不提供多用户、公网暴露、TLS、跨机分布式执行或跨机租约。
- 只处理公开商品数据；不登录、不付费、不绕过年龄门或访问控制，也不代答挑战验证码；逐站边界见[合规检查清单](../docs/17-合规检查清单.md)。
- 浏览器 `load_more`／`infinite_scroll` 只支持追加型列表；更复杂交互使用 hybrid adapter，但复杂内部滚动、任意点击序列和表单提交未实现，真实站点替换式虚拟列表仍为低优先级缺口。
- 浏览器／hybrid 槽位可通过同一 SQLite 账本在多个 worker 间协调；跨机配额和其余跨进程资源配额尚未闭合。
- 新站首次构建和规则修复仍可能需要技术复核；真实 Safari、读屏、跨物理设备等未闭合验收边界见[交接与继续](../docs/15-交接.md)与[规格索引](../docs/specs/README.md)。
