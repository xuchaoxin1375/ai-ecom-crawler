# 生产应用（app/）

**AI 建规则、平台管规则运行的生产应用**：构建期由 AI 分析站点、生成、验证和修复规则；运行期由确定性执行器按固定规则版本采集；本目录提供本地 Web 工作台、任务账本、执行器和导出 CLI。能力范围覆盖任务树与运行、规则版本与构建 Agent、浏览器和 hybrid 采集、导出与运行分析、代理监控和系统设置；历史实现与验收记录见[交接与继续](../docs/15-交接.md)、[规格索引](../docs/specs/README.md) 和[交接归档](../docs/15-交接-归档.md)。本文保留本地运行、测试、CLI/API 与数据契约参考。

> 2026-12-02 批次核心退役：`batches`、`batch_sites`、`batch_id`、`/api/batches/*` 和隐藏接入批次已从代码、数据库与现行工作台删除；任务只归属任务树节点。历史批次设计与验收记录保留在 `docs/45`、`docs/48`、`docs/58` 等文档中，仅作背景。

**文档导航**：[边界](#边界) · [当前范围](#当前范围) · [布局](#布局) · [环境与测试](#环境与测试) · [启动项目](#启动项目) · [CLI](#cli) · [输入契约](#输入契约) · [输出契约](#输出契约) · [已知限制](#已知限制)

当前状态、活跃规格与下一步以[交接与继续](../docs/15-交接.md)和[规格索引](../docs/specs/README.md)为准；本文保留运行、测试、CLI/API 参考和实现边界。

## 边界

- `docs/` 是业务口径与验收的唯一入口；`app/` 不复制业务规则，只提供机器可执行的投影。
- `experiments/` 是实验与原型，不作为生产代码；本目录从原型的契约结论重建，不复制站点证据或任务数据库。
- `app/` 不进入 `scripts/export_docs.py` 的文档包；文档导出仍只包含 `docs/`。
- 生产代码最终闭源；第三方依赖保留各自许可证。

## 当前范围

以下为实现范围摘要；各切片的验收与待办以[交接与继续](../docs/15-交接.md)和[规格索引](../docs/specs/README.md)为准。

已实现：

- 候选商品记录的形状校验与业务归类。
- 正价、变体最低价、税价候选、币种、市场一致性。
- 描述 HTML 白名单清洗、裸文本转 HTML、完整／部分／摘要／未提供状态。
- 主图相对路径解析与占位图识别。
- 分类过滤、选项合并与 `attributes` 兼容序列化。
- 9 列业务 CSV、`task-result.json`、内部记录和排除／失败诊断。
- 计数不变量、`outcome` 推导、`quality_exceptions` 异常索引。
- 停止证据与语言检查：`ACCESS_DENIED` 记录 `stop_detail_code`（`challenge_unresolved`、`http_401`、`http_403`）和 `stop_evidence`；`LANGUAGE_MISMATCH` 在首次 HTML 导航页和商品页比较 `site.locale` 与实际语言，记录 `language_check` 和可用 `hreflang` 入口，任务详情显示对应标记。
- `export`、`validate`、`preflight`、`run`、`submit`、`worker`、`pause`、`resume`、`cancel`、`status`、`list`、`reset-content` 和 `serve` CLI 子命令。
- 声明式规则包读取与校验；`entry_links`、`sitemap`、`listing`、`html_index`、`public_json` 发现来源。
- Shopify JSON 产品源：`schema_version: "1.3"` 的 `product_source: shopify_json` 从 `/products.json` 映射商品字段，描述不足或 JSON 被挡时回退 HTML／discovery；见 [ADR 0020](../docs/adr/0020-shopify-json产品源.md)。
- 静态发现、获取、提取、基础重试和 SQLite 任务账本。
- 浏览器 fetcher：`fetch.default_engine: browser`、`fetch.per_url_type` 按 `navigation`／`product` 路由、Patchright CDP 启动、任务级 profile、`wait_selector`／`wait_until`／`wait_ms`／`network_idle`、渲染后的有效状态读取和任务级进程／目录登记回收。
- 浏览器列表推进：`schema_version: "1.2"` 的 `listing` 支持 `load_more`（按钮点击）和 `infinite_scroll`（window／容器滚动），记录 `steps`／`items`／`stop`；只支持追加型列表。
- `run` 执行 product 任务并自动接入 D02 导出。
- 单 worker 控制面：`submit` 入队，`worker` 常驻执行，`pause`／`resume`／`cancel` 从另一个进程改账本，runner 在检查点响应并拒收迟到结果。
- 跨进程任务租约：`tasks` 表保存 `lease_owner`、单调递增的 `lease_token`、到期时间和心跳；`claim_tasks` 原子领取，心跳线程续约，过期任务由任意 worker 对账回收，旧持有者的写入按租约条件拒绝。
- `task_resources` 资源登记：登记子进程 PID 和 profile／临时目录；任务结束、取消或过期接管时按租约令牌回收，避免误删新持有者的资源。
- 构建 harness 适配器：`harness/` 提供 `HarnessAdapter`、`OpenCodeHttpAdapter`、`OpenCodeServer`、构建工作区、HTTP/SSE 客户端和事件归一化；真实 `opencode serve` 的 session／事件／权限探针已跑通。
- 构建期依赖请求桥：每个工作区写入 `request-dependency` 插件，Agent 调用 `request_dependency` 后写 `control/dependencies/requests/<id>.json`；`DependencyBridge` 在 host 侧按 `DependencyPolicy` 返回基线／allowlist 结果、安装 allowlist 包、挂起一次性审批或取消未决请求，再写 `responses/<id>.json`。安装支持 build 解释器的 `pip` 和 `uv pip --python`，安装后用 `importlib.metadata` 验证版本。
- 任务树与批次退役（2026-12-02）：`batches`、`batch_sites`、`batch_id`、`batch_folders`、`/api/batches/*`、隐藏接入批次和批次导入弹窗均已删除；旧库首次以可写模式打开时直接删除旧表、旧列和旧索引。工作台仅用目录与任务节点组织规则、运行和接入状态；历史设计见 `docs/48`、`docs/58`。
- 前端：`frontend/` 是唯一 React 前端，覆盖任务工作台（任务树、最近任务、运行信息）、任务列表／详情、构建记录／详情、模型配置、订阅用量、代理监控、监视（占用与运行开销）和系统设置；批次列表、批次详情、站点详情和批次导入弹窗已退役。
- 任务接入入口：没有规则的任务节点在启动时创建接入构建；构建成功后规则以 `candidate` 安装，任务节点随即拥有可用规则。已有规则的任务可启动运行、查看构建时间线和候选版本；修复默认只产生候选，需在任务详情人工激活。修复 brief 自动带当前任务的计数、覆盖、内容审计、前 10 条质量异常和最多 8 个样本 URL。任务详情提供 SSE 构建时间线（思考、工具调用、可见文本按时间合并；思考默认展开并实时追加）、“验证失败后自动修复 1 轮”、“全量目录”和“归档样例页面”；本地试点默认开启实时思考并写入 trace，`ECOM_BUILD_CAPTURE_REASONING=0`／`ECOM_BUILD_PERSIST_REASONING=0` 可关闭；构建启动前 host 机会式探测 robots.txt，只把 `Sitemap:` URL 注入 brief，失败不阻塞，不读整份、不按 disallow 拦截；构建 workspace 写入 `work/AGENTS.md` 固定阅读顺序和“不要读 robots 全文”的规则；全量目录只提高规则目标商品数，验证仍用少量商品，通过后从任务节点启动全量采集，不设商品数或时长上限。
- 描述块合成与审计：规则可用 `compose` 按 DOM 顺序合并叙事正文、`ul.feature-list`、规格标签页等多个块，块级去重并支持 `exclude_selectors` 排除促销角标；`extract.fields.description_html.audit.blocks` 声明必须进入最终描述的页面块。主机验证会检查 `content_audit.description_gaps`，有缺口时触发自动修复；任务结果的 `content_audit` 记录审计商品数和缺口样例，任务详情显示“内容完整度”。
- 已采数据预览：站点详情在任务运行中每 3 秒刷新最近有效商品，展示图片、名称、价格、品牌／分类和来源链接；任务结束后保留最近 10 条预览。下方“CSV 表格预览”按导出 9 列结构分页展示（运行中读 `products.jsonl`，结束后读 `products.csv`），支持关键词搜索、字段范围、缺图／缺价／缺描述筛选、表头排序和行复制；输入完整 URL 可核查本次运行的 CSV 命中与工作项状态；点击主图在弹窗内查看大图并支持缩放、复制 URL、下载和打开原图，点击“查看全文”在弹窗内查看完整描述并支持复制文本／HTML 和打开商品页链接。
- 构建 trace：每次构建在 `out/trace.json`／`out/trace.md` 记录阶段、工具调用、输入摘要、截断输出、可见消息、tokens／费用、主机验证结果、自动修复轮次和样例存档统计；本地试点默认捕获并写入 reasoning，并写 `out/agent-activity.jsonl`；`ECOM_BUILD_CAPTURE_REASONING=0`／`ECOM_BUILD_PERSIST_REASONING=0` 可关闭。模型、provider 和 variant（思考等级）在构建状态和 trace 中标出。验证前先静态编译规则里的 CSS／XPath 选择器，避免把 `plan_error` 拖到真实抓取阶段。
- Agent 对话时间线：构建和任务详情先显示启动指令、`build-brief.md`、自动修复和人工补充指令；输入指令卡默认收起，点击卡片或全局“展开全部”展开，简报作为二级折叠；输入提示词写在构建工作区 `out/prompts.jsonl`，人工补充指令正文写入 `build_continuations.message_text`。构建、修复、重写启动指令使用中文，`work/AGENTS.md` 要求可见思考摘要、过程说明和总结使用简体中文；代码、路径、YAML 键、选择器、URL 和站点原文保持原样，历史构建不回溯。Markdown 使用 Streamdown（CJK 插件）；代码块按 L0／L1／L2／L3 + D 分级，围栏、`write` 和 `edit`／`patch` 使用行号与精细 Shiki 分包高亮，未知语言回退纯文本，完整源码仍用 CodeViewer；失败、中断和成功构建都可继续同一会话，继续先返回 202、会话连接在后台完成；当前轮耗时由 `turn_elapsed_seconds` 返回。头部可切换经典版和新版预览（新版按轮次分组、固定输入框、Running 可停止本轮），选择存入 `ecom.agentTimeline.version`。设计见 [83](../docs/83-Agent对话时间线与输入提示词设计.md)、[100](../docs/100-Agent时间线输入指令折叠与中文回复设计.md) 和 [101](../docs/101-Agent时间线代码块分级与语法高亮设计.md)。
- 出口代理：`ECOM_FETCH_PROXY`／`ECOM_BUILD_PROXY`、`--proxy` 和构建 API `proxy` 支持静态／浏览器出口；构建、验证和任务运行沿用同一出口，规则包不写代理 URL。2026-11-23 用 mihomo US 出口将 `sixmoondesigns.com` 的 CNY 样本修正为 USD 3／3。
- FastAPI API：健康、规则目录、任务列表／详情、创建／启动／暂停／恢复／取消／归档／还原、URL／商品分页、SSE 和 zip 导出。
- 账本增加 `site_key`、`domain_key`、`market`、`rule_path`、`archived_at` 和创建幂等键；旧库自动加列。

尚未实现：

- 虚拟列表、任意点击序列和 POST／GraphQL；当前 `load_more`／`infinite_scroll` 只支持追加型列表，内部滚动容器（`container`）的追加型列表已有本地 fixture。
- 跨进程 A20 的真实资源配额和浏览器实例配额；跨机租约为 v1 外，当前租约在单机 SQLite 上验证。
- 永久移除、异步残留回收；任务节点接入、验证失败自动修复 1 轮、构建记录列表／详情、失败构建手动继续和权限／依赖审批已接入。真实模型 `request_dependency` 调用已走查，生产安装器仍需显式 opt-in。A16 1280 已于 2026-11-23 验收；Chromium／Edge／Firefox／Playwright WebKit 四引擎已自验，真实 Safari／读屏未测。
- 跨机浏览器孤儿回收为 v1 外；本机强杀 worker 后的租约接管已演练，浏览器进程和 profile 会被回收。

## 布局

- `src/ecom_crawler/`：应用代码。
- `src/ecom_crawler/runtime/`、`executor/`：从 R06 抽取的静态运行时和提取器；`runtime/browser.py` 是 Patchright CDP 浏览器 fetcher。
- `src/ecom_crawler/web/`：本地 FastAPI 应用；`web/monitor.py` 承载监视服务与路由，由 `web/app.py` 装配依赖后注册。进程组采样在 `runtime/process_metrics.py`，存储扫描与 `sqlite_usage()` 在 `runtime/storage_scan.py`。
- `frontend/`：React 19 + TypeScript + Vite + Tailwind v4 的唯一前端（任务工作台 + 任务列表／详情 + 构建记录 + 模型配置 + 订阅用量 + 代理监控 + 系统设置）；批次管理面已删除；构建产物挂在 `/`；设计依据见 `docs/35` 和 ADR 0012。
- `src/ecom_crawler/execution.py`、`bridge.py`：执行入口与 R06→D02 转换。
- `schemas/`：候选输入、内部商品记录和任务结果的 JSON Schema。
- `tests/`：T1 契约／单元测试和本地 fixture 集成测试，无外部网络。
- `pyproject.toml`：独立依赖与 `ecom-crawler` 入口。
- `uv.lock`：应用依赖锁定。

## 环境与测试

从仓库根目录运行。先准备 Python 3.11+ 和 `uv`，首次运行或锁文件变化后用 `python -m uv sync --project app --extra dev --frozen` 安装开发依赖。全量测试还需要 Node.js 24（仓库根 `.nvmrc`）和 Patchright Chromium，安装 Chromium 的命令见下方。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -k price_regression
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py all -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py all --jobs 1 -q
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
```

不带参数时运行基础契约快跑组。涉及任务或工作台接口时运行 `api`，用进程内 FastAPI `TestClient` 和临时 SQLite，可加 `-k` 定位到具体用例。运行 `all` 无需手动启动面板，涉及采集和浏览器的用例会自行启动本地夹具。`all` 默认按 CPU 选择 2～4 个 worker（4 核及以下 2，10 核 4），Windows 使用 Job Object、Linux 和 macOS 使用独立 session 进程组回收进程树；`--jobs N` 可显式指定，`all --jobs 1` 回退串行，带 `-k` 且未显式指定 `--jobs 2+` 时自动串行。大模块按用例拆分，分片优先使用 `tests/test-timings.json` 的逐用例耗时。`parallel` 对应构建和运行时两组。CI 使用默认并行 `all`，有失败或跳过时返回非零。`-q` 保留模块和分片耗时。 [后端测试分组](../docs/23-测试策略.md#后端测试怎么跑) · [什么时候起服务](../docs/23-测试策略.md#什么时候起服务)

进程级恢复演练是单独入口，不进入默认测试发现；它启动真实 `serve` 子进程并在请求在途时强杀，覆盖整机断电式接管、商品明细丢失后的导出重建，以及不可重建时的明确异常。演练使用临时账本和回环 fixture，证据目录不要放入仓库：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/recovery_drill.py all --root <证据目录>
```

`jsonschema` 和 `ruff` 是开发依赖；`jsonschema` 缺失时测试会失败，不会 skip。应用运行依赖包括 `httpx2`、`lxml`、`pyyaml`、`scrapling[fetchers]`、`patchright`、`protego`、`fastapi`、`uvicorn` 和 `psutil`；`httpx2` 同时为 FastAPI `TestClient` 提供 HTTP 客户端；`scrapling[fetchers]` 会带 `curl_cffi`、`playwright`、`browserforge` 和 `msgspec`。浏览器模式还需要 Chromium：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python -m patchright install chromium
```

`real_chrome: true` 时使用系统 Chrome／Edge，不依赖 Patchright 的 Chromium 下载。

前端测试分层跑（`app/frontend`，`vmThreads` 池）：

```powershell
npm test -- src/features/codec/CodecBenchPage.test.tsx   # 迭代期：定向单文件，约 2 秒
npm run test:changed                                     # 提交前：按 git 变更选相关测试
npm test                                                 # 全量：113 文件约 20 秒，或 npm run verify 一次跑完提交门
```

## 启动项目

完整部署、依赖版本、升级、跨机器迁移、回滚和 Electron 打包边界见[部署与迁移指南](../docs/94-部署与迁移指南.md)；本节保留开发机最短启动路径。

本地入口同时提供 Web UI、API 和托管 worker；`serve` 默认绑定 `127.0.0.1:8765`，端口固定使用 8765，不要为绕开占用换端口。`--db` 和 `--out-root` 必填；`--rules-dir` 用于规则匹配、任务创建和站点构建，不配置时页面只能查看已有任务。需要从可信局域网的另一台设备访问时，使用下方[局域网访问](#局域网访问)命令，必须同时提供访问密钥。

前置：

- Python 3.11+ 与 `uv`；本项目命令统一用 `python -m uv`，不假设 `uv` 在 PATH。
- `frontend/dist` 不提交；没有构建产物时 `/` 返回 503 `UI_NOT_BUILT`。
- 浏览器采集需要 Chromium：`python -m patchright install chromium`；只跑静态规则时可不装。

首次或前端代码变更后构建前端：

```powershell
cd app/frontend
npm install
npm run build
cd ..\..
```

Node 版本以仓库根 `.nvmrc` 为准（当前 24），CI 也从该文件读取。提交前按[前端测试策略](../docs/23-测试策略.md#前端测试怎么跑)选择相关测试或全量，并完成静态检查和构建。`npm --prefix app/frontend run verify` 一次运行与 CI 相同的检查和全量测试。

列表、表格或响应式改动还要在用户实际入口 `8765` 上跑几何检查，并实际打开截图逐张审阅：

```powershell
python -X utf8 -m uv run --project app --extra dev --frozen python scripts/check_ui_geometry.py --base-url http://127.0.0.1:8765 --require-tables --screenshot-dir /path/to/evidence/geometry
```

脚本检查页面横向溢出、表头相对滚动容器偏移、表头/首行对齐和控制台错误；截图是辅助证据，不能替代 Agent 实际查看。只生成截图、只给路径或只跑脚本，视觉验收仍记为 `NOT_RUN`。

启动服务（数据放仓库外，路径替换为本机证据库）：

```powershell
$data = "C:\path\to\evidence\workbench"
New-Item -ItemType Directory -Force -Path $data, "$data\out", "$data\rules" | Out-Null
python -m uv run --project app ecom-crawler serve --db "$data\tasks.db" --out-root "$data\out" --rules-dir "$data\rules" --port 8765
```

打开 `http://127.0.0.1:8765/workbench`；任务入口是 `http://127.0.0.1:8765/tasks`，构建记录入口是 `http://127.0.0.1:8765/builds`，代理监控入口是 `http://127.0.0.1:8765/proxies`，编解码工作台入口是 `http://127.0.0.1:8765/tools/codec`（侧栏“工具 → 编解码工作台”，纯浏览器本地转换）。停止用 `Ctrl+C`；重启前先停旧实例并继续使用 8765。服务启动后才构建 `frontend/dist` 时，要重启服务才可用。

前端外壳几何门禁（需 8765 已运行）：

```powershell
python scripts/check_frontend_shell.py --base-url http://127.0.0.1:8765
```

开发期频繁登录不便时，可以给 `serve` 加 `--dev-no-auth`：仅从 `127.0.0.1`／`localhost`／`::1` 发起、且 Host 头也是回环名称的请求跳过访问密钥；局域网设备仍然需要登录。它不删除密钥，去掉参数或关闭设置页开关即可恢复。`scripts/serve_dev.py start|restart --dev-no-auth` 会保存该参数，`--no-dev-no-auth` 清除。

### 开发实例与前端热更新

开发期用 `scripts/serve_dev.py` 管理 8765，避免每个 agent 另开端口并留下旧实例：

```powershell
python scripts/serve_dev.py status
python scripts/serve_dev.py status --scan 8700-8899
python scripts/serve_dev.py start --db "$data\tasks.db" --out-root "$data\out" --rules-dir "$data\rules"
python scripts/serve_dev.py restart
python scripts/serve_dev.py restart --host 0.0.0.0   # 切到局域网可访问，见下方「局域网访问」
python scripts/serve_dev.py stop
python scripts/serve_dev.py prune --ports 8775,8877-8879
```

- `status` 比较运行实例的代码指纹、前端挂载和当前工作区；8765 正在运行且不落后时退出码为 0。旧实例没有本地身份接口时会显示 PID，并可用 `restart` 从启动命令行接管。
- 启动参数、PID 和日志写入仓库外可忽略的 `.runtime/`；`start` 在端口已占用时拒绝再开一个实例。`prune` 默认预演，加 `--yes` 才停止可确认的 ecom-crawler 实例。
- 前端日常迭代用 Vite：`npm run dev` 打开 `http://127.0.0.1:5175/`，HMR 立即生效；代理目标默认 `http://127.0.0.1:8765`，需要临时实例时用 `ECOM_API_TARGET` 覆盖。
- 验证构建产物时执行 `npm run build` 后打开 8765；已打开页面命中旧 chunk 时会自动刷新一次（20 秒内只尝试一次），通常不用手动刷新。只有启动时 `frontend/dist` 不存在、前端未挂载，或后端代码／启动参数变化时才执行 `restart`。停止或重启会中断在途采集；构建在服务停止后标记中断，可在构建详情继续。
- `--host` 会写入 `.runtime` 并在之后的 `restart` 中复用；切回仅本机用 `python scripts/serve_dev.py restart --host 127.0.0.1`。账本已保存访问密钥哈希时，不需要再传 `ECOM_SERVE_TOKEN`；`--dev-no-auth` 只免本机回环登录，局域网设备仍需访问密钥。计划内重启先把运行中任务暂停到 `PAUSED`，重启后再手动继续。

详细决策与失败边界见[开发实例管理与前端热更新](../docs/50-开发实例与前端热更新.md)。

### 日志与诊断

应用默认在 `<db 所在目录>/logs` 写 `app.log`、`access.log` 和 `startup.ndjson`，按大小轮转；`serve` 可用 `--log-dir`、`--log-level`、`--no-access-log` 或 `ECOM_LOG_DIR`、`ECOM_LOG_LEVEL`、`ECOM_ACCESS_LOG` 调整。日志目录不可写时只回退控制台，不阻断启动。

```powershell
python -m uv run --project app --frozen --no-sync ecom-crawler serve `
  --db "$data\tasks.db" --out-root "$data\out" --rules-dir "$data\rules" `
  --port 8765 --log-dir "$data\logs" --log-level INFO
```

- `startup.ndjson` 记录每次启动的 `starting`、`started`、`failed` 和 `stopped`；启动失败包含阶段、错误摘要和有界回溯。
- `scripts/serve_dev.py` 的进程日志在 `.runtime/serve-<port>.log`，启动失败还会写 `.runtime/serve-<port>-failures.ndjson`；`status` 显示上次失败。
- 系统设置「数据与环境」的“下载诊断包”调用 `GET /api/system/diagnostics`，可带 `task_id` 或 `build_id` 收集单次运行／构建证据；诊断包不包含数据库、规则、商品 CSV、Cookie 或访问密钥。
- 每个构建的 harness 原始输出在 `out/builds/<build_id>/logs/opencode.log`，构建详情可下载。设计见[运行日志与启动诊断设计](../docs/107-运行日志与启动诊断设计.md)。

### 结构化探测与证据输出

读取任务、构建或页面 JSON-LD 时，优先用 `scripts/live_probe.py`，不要直接打印完整 API JSON 或整页 HTML。stdout 固定输出一个 JSON 报告，进度写 stderr，原始响应通过 `--out` 落盘；空结果、HTTP 错误和等待超时都返回 `ok: false` 与非零退出码。

```powershell
python scripts/live_probe.py health
python scripts/live_probe.py task web-abc123
python scripts/live_probe.py build build-abc123 --out "$data\evidence\build.json"
python scripts/live_probe.py wait-build build-abc123 --timeout 900 --quiet
python scripts/live_probe.py jsonld https://example.com/p/1 --proxy http://127.0.0.1:7897 --out "$data\evidence\page.html"
```

- `task`／`build` 只输出状态、计数、规则、模型、验证原因和 token 等关键字段；需要完整响应时加 `--out`。
- `wait-task`／`wait-build` 默认每 5 秒检查一次，只在状态变化时向 stderr 写一行，结束时 stdout 输出最终摘要；`--quiet` 关闭进度。
- `jsonld` 只输出 `Product`／`ProductGroup` 的字段；原始 HTML 只写入 `--out`，不回显全文。
- 脚本只读，不创建任务或构建；退出码 `0` 成功，`2` 为可预期失败（含空结果、HTTP 错误、超时），`130` 为用户中断。`--help` 列出全部参数和示例。

### 备份与恢复任务交付

1. 记录当前应用版本及 `--db`、`--rules-dir`、`--out-root`。先让在途任务结清，停止 `serve` 和同账本的独立 worker。
2. 将账本、规则目录和输出目录备到同一份私有备份。用 SQLite Backup API 生成独立账本，目录保留原结构和历史版本。运行记录、CSV 和结果清单共同决定交付内容。
3. 先在空目录还原一套，使用原启动命令替换三个路径并追加 `--read-only`。打开[工作台](http://127.0.0.1:8765/workbench)，从任务详情下载任务导出包并核对任务编号和 CSV 内容。
4. 要恢复运行中的任务，先恢复到记录中的原路径，再用原启动参数启动。任务规则路径、构建工作区及自定义归档路径可为绝对路径。OpenCode 未结束会话还依赖原 harness 会话存储。另一路径的只读下载演练只验证历史交付。

备份位置含运行数据和配置，只保存在有权限的仓库外目录。跨机器迁移与回滚边界见[部署与迁移指南](../docs/94-部署与迁移指南.md#跨机器迁移)与同页的[回滚与恢复](../docs/94-部署与迁移指南.md#回滚与恢复)；历史批次演练只作背景，当前以任务运行和任务导出为准。

### 重置旧内容

任务自带规则模型上线后，旧站点规则任务不再迁移。确认要清空旧任务时，先停止 `serve`，再执行：

```powershell
python -m uv run --project app ecom-crawler reset-content --db "$data\tasks.db" --rules-dir "$data\rules"
# 上面只打印将删除的行数；确认后追加 --yes 执行
python -m uv run --project app ecom-crawler reset-content --db "$data\tasks.db" --rules-dir "$data\rules" --yes
```

命令默认 dry-run。`--yes` 会先把账本和规则目录备份到 `<db 目录>/backups/`（可用 `--backup-dir` 改位置），再删除任务、运行、构建、反馈、规则版本、站点规则、激活和回收站内容；`app_settings` 保留。旧数据不可恢复时只能从备份还原。


### 局域网访问

默认只绑定回环地址。需要从同一可信局域网的另一台电脑操作任务或构建时，显式绑定 `0.0.0.0` 并提供访问密钥。开发期已用 `scripts/serve_dev.py` 管理实例时，不必改用下面的直启命令，直接 `python scripts/serve_dev.py restart --host 0.0.0.0` 即可：它复用 `.runtime` 保存的参数，账本已有访问密钥哈希时无需再传 `ECOM_SERVE_TOKEN`；切回仅本机用 `restart --host 127.0.0.1`。直启方式（首次启动、没有已存密钥时用）如下：

```powershell
$env:ECOM_SERVE_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(24))"
$data = "C:\path\to\evidence\workbench"
python -m uv run --project app ecom-crawler serve --db "$data\tasks.db" --out-root "$data\out" --rules-dir "$data\rules" --host 0.0.0.0 --port 8765
```

在另一台电脑打开启动输出里的 `http://<本机局域网 IP>:8765/workbench`。浏览器会打开登录页：用户名固定为只读的 `ecom`，输入访问密钥即可；浏览器密码管理器可以保存和填充这一组凭据。登录成功后使用 30 天会话 Cookie。命令行脚本仍可用 HTTP Basic：`curl -u "任意用户名:<访问密钥>"`。

- 访问密钥 1–256 个字符，首尾空白会被去掉；可在启动参数／环境变量提供，也可在 `/settings` 自定义或随机生成。非回环 `--host` 没有可用密钥时拒绝启动；设置密钥后，回环访问同样需要登录。
- Host 只接受回环、本机检测到的地址／主机名，以及 `--allow-host <名称>` 追加的名称；用 mDNS 名称（如 `my-pc.local`）访问时把它加进 `--allow-host`，可重复传入。
- 写请求仍要求同源 `Origin` 和 `X-Requested-With`；`--read-only` 下开放局域网时，认证通过后写接口仍返回 403 `READ_ONLY`，但登录和退出仍可用。
- 局域网入口使用 FastAPI 托管的根路径（需要先构建 `frontend/dist`）；Vite 开发服务仍绑定 `127.0.0.1:5175`，不作为局域网入口。
- Windows 防火墙：前台直启时系统可能弹出入站允许对话框，只允许专用网络。`serve_dev.py` 是后台启动、不会弹窗，本机网络分类为公用时也不会自动放行；此情形在管理员 PowerShell 执行下面命令，只放行本地子网的 8765 入站，不要放行任意来源：`New-NetFirewallRule -DisplayName "ecom-crawler 8765 (LAN)" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8765 -RemoteAddress LocalSubnet -Profile Any`。重启后用 `netstat -ano -p tcp` 确认监听是 `0.0.0.0:8765`，并在另一台设备打开局域网地址（API 未登录应返回 401、页面应能打开登录页）；只在本机用局域网 IP 访问不能单独证明另一台设备经防火墙可达。
- 这是**可信局域网**的临时访问方式：HTTP 明文传输，访问密钥和会话 Cookie 可被同网段嗅探；不提供 TLS、多用户、独立账号或公网暴露。不要做端口映射、反向代理公网或跨不可信网络使用；需要这些能力时另做安全设计。
- 启动输出只打印可用地址和认证方式，不打印密钥；密钥轮换后所有设备需要重新登录。

### 系统设置

入口是 `http://127.0.0.1:8765/settings`（侧栏“规则与设置 → 系统设置”）。页面集中展示服务状态、访问范围、认证、worker 槽位、任务／构建队列、数据库大小、磁盘剩余、路径和版本。

「资源与运行」分别设置同时采集任务数和同时分析规则的任务数。两个字段均接受正整数，默认各 1，应用重启后生效。恢复默认清除相应页面配置。显式 `serve --max-tasks` 或 `--max-builds` 优先于相应保存值。独立采集 worker 按自己的启动参数配置。规则分析覆盖首次接入、规则修复和主机验证，适用边界见[规则分析并发](../docs/37-构建Agent-Harness集成与使用说明.md#规则分析并发提案)。

- **局域网开关**：服务必须以非回环 `--host` 启动过，页面才能开关；关闭后非回环 Host 一律 403，绑定地址和端口仍需重启修改。
- **访问密钥**：可在页面设置自定义密钥，或生成随机密钥；账本只保存随机 salt 和 SHA-256 哈希。自定义密钥不回显，随机密钥只显示一次；轮换后所有设备都要重新登录。
- **本机开发免登录**：开发期可从本机回环入口跳过访问密钥，设置写入账本并立即生效；只对 `127.0.0.1`／`localhost`／`::1` 且 Host 为回环名称的请求生效，局域网仍需密钥。启动参数 `--dev-no-auth` 可强制开启；页眉和设置页会持续提示。
- **退出登录**：清除当前浏览器的会话 Cookie；其他设备需要退出时轮换密钥。
- **忘记密钥**：停止 serve 后运行 `python -m uv run --project app ecom-crawler reset-access-key --db <tasks.db>`；默认生成随机密钥并只打印一次，`--key` 可设置自定义密钥。该命令只改密钥哈希，保留局域网开关和其他数据，重启后生效。
- **持久化**：局域网开关和密钥哈希写入本地 SQLite，重启后继续生效。以回环启动时，页面提供 `--host 0.0.0.0 --port <port>` 重启参数；如果还没有密钥，先生成再重启。
- **边界**：关闭局域网时仍要求密钥，避免同网段伪造回环 Host；页面不采集系统 CPU／内存，不提供 TLS、多用户或公网暴露。
- **只读预览**：`--read-only` 下可以查看系统状态和登录，但开关、自定义／随机密钥按钮禁用；退出登录仍可用。

### 代理监控

入口是 `http://127.0.0.1:8765/proxies`（侧栏“采集工作台 → 代理监控”）。页面级页签是 `mihomo 实例` 和 `代理池`：实例页自动发现本机 mihomo（进程、常见配置目录和手动 controller），读取控制 API 的版本、模式、分组、listener、provider 订阅、累计流量和活动连接；1280 起左侧在线实例列表可见（离线实例不进入切换器），列表 sticky 在视口内并独立滚动，右侧详情滚动不带动列表；窄屏用下拉切换。列表宽度可拖拽或键盘调整，双击/Enter 还原并持久化；窗口窄于 `xl` 时上下堆叠。代理池页按供应商展示，当前供应商 Webshare，按“全部／美国／欧洲／英国／德国／法国／意大利／西班牙／其他”分组，显示账号套餐、带宽、请求和失败统计；`provider` 查询和 `POOL_PROVIDERS` 注册表为后续供应商预留，不按供应商新增顶级页签。实例发现、实例详情和池加载显示旋进动画与当前动作，不把空白等待留给用户。原生页提供切换 Selector 节点、按组测速、刷新 provider、关闭单条／全部连接和切换模式；实例详情的「面板」页签打开应用托管的 metacubexd 工作区弹窗（页眉下方、应用导航右侧，接近铺满主内容区），弹窗顶部可切换在线实例、刷新或在新标签打开，切换实例后自动连接，不需要手填 controller 地址或 secret；关闭后回到概览。

- 只接受回环 controller（`localhost`、`127.0.0.0/8`、`::1`）；controller secret 从运行时配置读取，不返回前端、不写日志或偏好导出。
- Webshare API key、名单下载 URL 和出站代理保存在 `<db 所在目录>/proxy/proxy-sources.json`（仓库外私有配置），也支持 `ECOM_WEBSHARE_API_KEY`、`ECOM_WEBSHARE_DOWNLOAD_URL`、`ECOM_WEBSHARE_PROXY` 环境变量覆盖；API 只返回掩码，页面可保存、测试或清除 key。
- mihomo 配置卡按国家/地区生成 `WEBSHARE-ALL/US/EU/GB/DE/FR/ES/IT` 八个 `load-balance` 组和 `17400`–`17407` 八个 listener；欧洲组聚合 GB/DE/FR/IT/ES。节点来自文件 provider，普通刷新只重写 provider 并调用 `PUT /providers/proxies/webshare`，不改主配置。
- provider 和运行配置写到目标实例的 `-d` home（`<home>/webshare-provider.yaml`、`<home>/webshare.generated.yaml`），原 `-f` 配置同步为启动副本；这是 mihomo 的安全路径限制。应用/回滚需要确认，先备份再 `mihomo -t` 校验，失败恢复；主配置和 API 不含节点口令，口令只在 0600 provider 文件。
- 流量／连接 5 秒刷新，分组／provider 结构 30 秒，实例发现 60 秒；`--read-only` 下隐藏控制、保存、手动实例编辑和配置应用，写接口返回 403 `READ_ONLY`。
- metacubexd：应用按固定版本 `1.278.1` 与 SHA-256 安装到 `<db 所在目录>/proxy/metacubexd/<version>/`（镜像优先，原站回退，保留 LICENSE 和 `config.js`），由应用同源托管 `/api/proxies/instances/{id}/panel/ui/`；面板的 controller HTTP 和 WebSocket 请求经应用回环代理转发，secret 只在服务端注入，不进入 iframe URL、localStorage 或日志。生成配置仍可选写 `external-ui: ./metacubexd-ui`，作为 mihomo 原生 `/ui/` 回退；实测 mihomo 只在启动时挂载该路由，热重载后仍 404，原生回退需要重启实例，应用面板不依赖重启。
- 请求日志：实例详情「请求日志」页签通过应用 WS 代理连接 mihomo `/logs`，只消费打开页签之后的实时流，最多保留最近 500 条在浏览器内存；结构化显示时间、级别、来源、目标、规则和出口，支持级别阈值、搜索、暂停/继续、清空和自动跟随，不写服务端、不进入审计正文。窄屏只保留状态与搜索，级别和暂停/清空收进「筛选与操作」菜单。
- 边界：不支持非回环 controller、TUN／系统代理管理、任务自动选出口或 v2rayN；应用面板只代理已发现回环实例的 controller，不提供远程 mihomo 或云面板；面板宽度小于 768px 时弹窗内改为新标签打开，不嵌入窄屏。
- 离线实例与启动：实例页在在线实例列表下方展示离线实例（不进入切换器），显示 controller、mixed 端口、配置路径与不可启动原因；可启动项提供「启动」，`POST /api/proxies/instances/{id}/start` 按 `MIHOMO_BIN` → 手动实例 `binary_path` → PATH → 已装 Clash Verge 位置／在线进程解析二进制，按 `-d home`（手动 `home` → 本机 `mihomo.pid` 清单映射 → 配置所在目录）后台脱离启动并写 `proxy/logs/mihomo-<id>.log`，轮询控制口最多 8 秒后就绪标记在线；不提供停止或重启。只读实例拒绝启动写接口并隐藏启动按钮；手动实例可选登记 `home` 与 `binary_path`。应用托管的 Webshare 目标实例会从 `proxy/webshare/state.json` 恢复为离线候选，重启后可直接启动；Webshare 配置目标不会回退到无关实例。
- 代理健康门禁：所有带有效代理的启动／恢复／续采／复跑／构建入口在放行前对代理 URL 的 host:port 做 1.5 秒 TCP 检查（任务／构建代理 → 服务默认 `--proxy` → `ECOM_FETCH_PROXY`）；不可达返回 409 `PROXY_UNHEALTHY` 与 `details.proxy`（含回环端口匹配到的实例及可启动状态），不改变任务或构建状态；工作台启动预览返回 `proxy` 健康对象并把不可达加入阻断项；全局「代理入口不可达」弹窗与预览内均提供「启动 mihomo」（匹配且可启动时）和「打开代理监控」。
- 分组、监听、连接、订阅、Webshare 池和 mihomo 配置组统一走 `components/ui/ListTable`（组合 `DataTable` 和标准工具条），提供列宽、列显隐、密度、排序和默认 `top-0`；宽表操作列固定在右侧，页面本身不横向溢出。
- 设计见 [124](../docs/124-代理监控与出口控制设计.md) 与 [132](../docs/132-代理健康检查与mihomo启动设计.md)，spec 与验证记录见 [SPEC-124](../docs/specs/SPEC-124.md) 与 [SPEC-132](../docs/specs/SPEC-132.md)。后端 `api` 组包含代理监控模块；前端使用共享 `ListTable`、`DataTable`、`Badge`、`MetricStrip` 和 `ConfirmActionDialog`。

## CLI

```powershell
python -m uv run --project app ecom-crawler --version
python -m uv run --project app ecom-crawler run --rule /path/to/rule.yaml --db /path/to/tasks.db --out-root /path/to/tasks --task-id sample-001 --task-type product --max-products 6 --proxy http://127.0.0.1:17211
python -m uv run --project app ecom-crawler audit-content --rule /path/to/rule.yaml --url https://example.com/product/1 --out /path/to/audit
python -m uv run --project app ecom-crawler submit --rule /path/to/rule.yaml --db /path/to/tasks.db --task-id sample-002 --proxy http://127.0.0.1:17211
python -m uv run --project app ecom-crawler worker --db /path/to/tasks.db --out-root /path/to/tasks --proxy http://127.0.0.1:17211
python -m uv run --project app ecom-crawler worker --db /path/to/tasks.db --out-root /path/to/tasks --allow-multi-worker --lease-ttl 30
python -m uv run --project app ecom-crawler serve --db /path/to/tasks.db --out-root /path/to/tasks --rules-dir /path/to/rules --port 8765 --proxy http://127.0.0.1:17211
python -m uv run --project app ecom-crawler serve --db /path/to/tasks.db --out-root /path/to/tasks --rules-dir /path/to/rules --host 0.0.0.0 --port 8765
python -m uv run --project app ecom-crawler reset-access-key --db /path/to/tasks.db
python -m uv run --project app ecom-crawler pause --db /path/to/tasks.db --task-id sample-002
python -m uv run --project app ecom-crawler resume --db /path/to/tasks.db --task-id sample-002
python -m uv run --project app ecom-crawler cancel --db /path/to/tasks.db --task-id sample-002
python -m uv run --project app ecom-crawler status --db /path/to/tasks.db --task-id sample-002 --json
python -m uv run --project app ecom-crawler list --db /path/to/tasks.db --state RUNNING
python -m uv run --project app ecom-crawler export --run-dir /path/to/run --out-dir /path/to/out
python -m uv run --project app ecom-crawler validate --run-dir /path/to/out
python -m uv run --project app ecom-crawler validate --task-result /path/to/task-result.json
python -m uv run --project app ecom-crawler preflight --rule /path/to/rule.yaml
python -m uv run --project app ecom-crawler preflight --rule /path/to/rule.yaml --json
```

- `run` 每次执行一个任务；product 任务完成后自动导出到 `<out-root>/<task-id>/export`，discovery 任务只写运行时 URL 清单和任务结果。
- `audit-content` 用渲染后的商品区文本和截图抽样核对规则提取覆盖：输出 `visual-audit.json`、未覆盖文本块和整页截图；这是人工审计工具，不替代批量提取。
- `run` 的退出码表示任务是否实际执行；业务结论看 `task-result.json` 的 `outcome`。计划或用法错误返回 2。
- `run` 是一次性入口，不提供可恢复的控制；需要暂停／恢复／取消时用 `submit` 入队，再在另一个 shell 运行 `worker`，用 `pause`／`resume`／`cancel` 控制。外部暂停 `run` 任务后，`run` 以 2 退出并提示用 `worker` 恢复。
- `serve` 默认只绑定回环地址；`--host` 为非回环地址时必须提供 `--access-token`／`ECOM_SERVE_TOKEN`（长度 1–256），或使用系统设置页已保存的密钥哈希；浏览器使用登录页和会话 Cookie，命令行仍可用 HTTP Basic，Host 只接受回环、本机地址／主机名和 `--allow-host` 追加项。`--dev-no-auth` 只让本机回环请求跳过访问密钥，局域网仍需密钥，适合开发期使用。默认启动托管 worker（持有 worker 单实例锁）；`--no-worker` 只提供 API／页面，执行由独立 `worker` 进程负责，写接口仍然可用；`--read-only` 要求账本已存在，不启动 worker，不创建可写构建管理，所有非 `GET`／`HEAD`／`OPTIONS` 请求返回 403 `READ_ONLY`，SQLite 以 `mode=ro` 和 `PRAGMA query_only=ON` 打开。页面关闭不会停止后台。
- 出口代理按任务或进程传入：`--proxy`、`ECOM_FETCH_PROXY`、`ECOM_BUILD_PROXY`。构建 API 的 `proxy` 会写入构建记录和任务节点，后续任务运行沿用。Worker 优先使用任务已记录的代理，未指定时使用进程默认代理。代理 URL 不接受凭据，API 展示会遮蔽 userinfo。
- 构建 trace 默认保存 reasoning；需要更小证据面时用 `ECOM_BUILD_CAPTURE_REASONING=0`／`ECOM_BUILD_PERSIST_REASONING=0` 启动服务，或在构建 API 传 `capture_reasoning=false`。trace 会截断工具输出、消息和 reasoning，不保存原始导出或整页 HTML。
- 任务详情的“模型输出”读取 `/api/builds/{id}/messages`：构建中显示流式时间线，结束后显示完整可见消息；`timeline` 按时间合并思考、工具调用和文本。reasoning 仅在显式保留时出现；未保留时页面会提示服务端开关和单次勾选条件。
- 规则激活：`ECOM_RULE_ACTIVATION_MODE=manual`（默认）下定向修复只产生候选，需在任务详情人工激活；`legacy` 恢复修复后自动激活。初始构建仍自动激活。`ECOM_BUILD_DISABLED=1` 在只读预览中保留构建读接口和历史，只拒绝新的构建／修复；候选规则详情和任务候选卡返回主机生成的字段级 `change_summary` 与规范化 `validation`（问题样本、回归计数、内容审计、证据哈希），不采用 Agent 自报的摘要。
- 旧版退役：旧 Vue 与旧原生控制台已删除，`/batch`、`/legacy`、`/static/index.html` 不再提供；前端构建缺失时根路径返回 503 `UI_NOT_BUILT`。v1 API 和数据不受影响。构建时间线和任务时间线在 SSE 断开后按 3／6／9 秒重试，最多 3 次，同时继续轮询；`end` 事件后不再重连。
- 规则账本迁移：服务停止后运行 `python -m ecom_crawler.migrate_rules --db <tasks.db> --rules-dir <rules>`；默认写 `<db>.migration-<timestamp>.json`，`--report` 可指定路径，`--dry-run` 只扫描。命令回填 `site_rules`、`rule_versions`、任务规则哈希和构建目标版本，不覆盖已有站点指针或版本，可重复执行；旧构建的 `change_summary`／validation 保持空对象，不伪造历史验证。
- 自动修复：默认允许 1 轮，`ECOM_BUILD_MAX_REPAIR_ROUNDS` 可调整（0 关闭），`ECOM_BUILD_REPAIR_SECONDS` 控制每轮额外时间（默认 240 秒）。构建 API 可传 `repair_rounds` 单次覆盖；验证失败时用同一 OpenCode 会话继续提示，并重跑静态预检与主机验证。轮次、错误和是否解决写入构建状态与 trace。
- 单次构建时间预算：构建 API 的 `max_seconds` 写入构建任务，watcher 以该值计算截止时间；`ECOM_BUILD_MAX_SECONDS` 只在请求未带预算时作为默认值。超时后取消会话，构建记录以 `build exceeded the wall-clock budget (<n>s)` 失败。
- 构建子进程环境隔离：`ECOM_BUILD_ISOLATE_ENV=1` 时 `opencode serve` 只继承 OS／运行时基础变量和显式 `env`，不继承宿主 tokens、会话和浏览器凭据；provider 认证需放在该账号自己的 OpenCode 配置中。该开关尚未用真实模型验证，默认关闭。
- 构建预检：`executor/preflight.py` 在联网验证前编译规则里的所有 lxml CSS 选择器和 `{xpath: ...}`；`:not(:first-of-type)` 这类 lxml 不支持的写法会在预检阶段直接报出，而不是等到商品页全部 `plan_error`。
- 页面存档：`--archive-mode off|sample|full`、`--archive-root`、`--archive-sample-limit`、`--archive-max-bytes`、`--archive-reuse` 和 `--offline`；任务启动 API/UI 也支持同名参数。`sample` 默认只存有限页数，用于规则复验；`full` 保存所有响应，`--offline` 仅对 `full` 有效。存档为 `<archive-root>/<host>/<url-hash>.html.gz` + `.json` 元数据和 `index.jsonl`，不保存图片／字体资源。
- 构建样例存档：构建面板勾选后，主机抓取 `evidence.sample_urls` 和入口／分类页到 archive；验证时优先复用。真实 bennytex 构建中预取 18 页、验证复用 14 次、只补抓 7 页。
- `worker` 默认 `--max-tasks 1`，按 `QUEUED` 取任务；Ctrl+C 停止领取新任务并等待已启动任务结束，已取消任务用 `cancel` 处理。
- `pause` 只接受 `RUNNING`，`resume` 只接受 `PAUSED`；重复请求按当前状态幂等返回，非法转移返回 2。
- `status` 和 `list` 是只读入口；`--json` 输出可直接给脚本消费。任务计数仍以 `task-result.json` 和 `docs/09` 为准。
- `export` 默认拒绝覆盖已存在的 `products.csv`／`task-result.json`；需要覆盖时加 `--force`。
- `export` 的退出码表示导出流程是否成功，不表示业务结论；业务结论看 `task-result.json` 的 `outcome`。
- `export` 的输入或任务元数据错误返回 2；`validate` 的校验失败返回 1。

## 浏览器规则（browser）

```yaml
fetch:
  default_engine: "browser"
  per_url_type:
    navigation: {engine: "static"}
    product:
      engine: "browser"
      wait_selector: "h1.product-name"
  browser:
    headless: true
    real_chrome: false
    disable_resources: true
    challenge_wait_ms: 0
```

- `browser` 接受布尔值或选项对象。选项包括 `headless`、`real_chrome`、`executable_path`、`wait_until`、`wait_selector`、`wait_selector_state`、`wait_ms`、`network_idle`、`network_idle_timeout_ms`、`disable_resources`、`challenge_wait_ms`、`timeout_ms`、`locale`、`timezone`、`user_agent`、`extra_flags`、`profile_name`。
- 浏览器按任务懒启动：一个 Chromium/Chrome + 一个 page，请求串行；任务结果在 `runtime.browser` 记录 binary／version／pid／profile，在 `access.browser_launched` 和 `resources.browser_pid` 记录是否使用。
- listing 的 `advance` 支持 `load_more`／`infinite_scroll`（需要 `schema_version: "1.2"` 且 listing 走浏览器）：

```yaml
discovery:
  sources:
    - type: listing
      url: "https://example.test/category/"
      product_link_selector: ".product a"
      advance:
        type: load_more
        button_selector: "#load-more"
        max_clicks: 3
        settle_ms: 1500
        no_new_stop: 2
    - type: listing
      url: "https://example.test/all/"
      product_link_selector: ".product a"
      advance:
        type: infinite_scroll
        container: "#product-grid"
        mode: scroll
        max_scrolls: 5
        settle_ms: 1500
        no_new_stop: 2
```

  `load_more` 点击按钮并等条目数增加；`infinite_scroll` 滚动 window 或指定容器。`max_clicks`／`max_scrolls`、`settle_ms` 和 `no_new_stop` 是有界停止条件；listing 工作项的结果会带 `advance` 统计，包括 `start_url`、`final_url`、`url_changes` 和 `urls`。虚拟列表只保留最后一批，不能用该实现直接采全量。

  先检查交互后的地址栏／`history.pushState`：如果变成稳定的 `?page=N` 或 `/page/N`，且直接请求该 URL 返回对应页，改用 `page_param`／`next_link`，不要继续点击或滚动。`load_more`／`infinite_scroll` 只用于 URL 不可寻址、直接打开回到首屏／空壳或虚拟列表的站点。基准站 `ecolaines.com/3-laine` 与公开练习页 `scrapingcourse.com/infinite-url` 都有这种 URL 可寻址模式。
- 浏览器子进程和 `<out-root>/<task-id>/browser-profile` 登记在 `task_resources`；正常结束、取消、租约过期接管都会回收。本机强杀 worker 后由新 worker 接管并回收的演练见 `experiments/d07/browser-mercerine/`。
- 首次响应可能是 403／429／503 挑战壳，站点自己的 JS 跳转后才出现正文；fetcher 在等待完成后读取 navigation timing 的最终 `responseStatus`，并可用 `wait_selector` 作为就绪条件。`browser` 引擎本身不点击、不代答验证码、不绕过登录或付费；需要求解挑战时改用 `stealth`，边界见 `docs/17` 与 ADR 0022。挑战识别是标题启发式，可能漏判或误判，最终以就绪信号、正文和任务结果为准。
- 浏览器 fetcher 是 thread-affine，浏览器任务不走线程池；暂停／取消在条目边界生效，单次导航仍受 `timeout_ms` 约束。

## Hybrid adapter（hybrid）

需要虚拟列表、网络重放、多步状态等 C2 交互时，规则包声明 `kind: hybrid`，把 discovery 交给包内 adapter，商品页仍由 `fetch`／`extract` 处理。运行时不 import adapter，而是按 `runtime.entrypoint` 启动子进程，传入上下文 JSON，按 NDJSON 读取 `discovered`／`done`／`error`。

```yaml
kind: "hybrid"
discovery:
  sources:
    - type: adapter
      url: "https://example.test/catalogue"
      advance: {item_selector: "a.product", container: "#feed", settle_ms: 100, no_new_stop: 1}
      max_batches: 10
      max_seconds: 30
  product_url_patterns: ['^/product/[^/]+$']
runtime:
  adapter_id: "virtual-list-patchright"
  adapter_version: "2026.11.22-1"
  entrypoint: "adapter.py"
  protocol: "ndjson-stdio-v1"
  capabilities: ["discovery"]
```

- adapter 子进程超时受 `source.max_seconds` 和任务 `max_seconds` 约束；超时按进程组终止（Windows `taskkill /T`，POSIX `killpg`）。stdout 写入 `<out-root>/<task-id>/adapter.ndjson`，输入上下文写入 `adapter-context.json`。
- 成功标准是 `done` + `discovered` 事件；`error` 或非零退出记为 `ADAPTER_FAILED`，不产生半成品商品。
- `task-result.json` 的 `runtime.adapter` 记录 `discovered`／`added`／`skipped`／`stop`／`batches`／`requests`／`elapsed_ms`。
- 当前只接入 adapter discovery，商品页仍由声明式 fetcher 处理。adapter 默认 `browser.profile_mode: ephemeral`，用临时 context，不分配 profile，也不产生 profile 清理；需要登录／挑战页／跨步骤会话时显式设 `profile_mode: task`，app 才分配任务级 `adapter-browser-profile`、登记到 `task_resources`，退出后删除，删除失败时按 profile 路径做 best-effort 进程扫描。`browser.proxy` 可传 `http`／`https`／`socks5` URL，不接受内嵌凭据。超时已按进程组终止。worker 启动时扫描 `out_root/*/adapter-browser-profile`，默认只删除 24 小时前且没有 live lease 的目录，作为强杀后的自愈兜底。浏览器实例配额（单进程／跨进程）已接入。本地端到端证据：`experiments/d07/virtual-list-hybrid/app-evidence/virtual-list-app-001/`；真实 JS 渲染列表证据：`experiments/d07/tissus-adapter/`（10／10）。

## 执行入口（run）

`run` 读取一个声明式或 hybrid 规则包，创建任务并在当前进程执行：

- 规则包：YAML manifest；`rule_id`／`rule_version` 必须与任务一致；声明式支持 `entry_links`、`sitemap`、`listing`、`html_index`、`public_json` 来源；hybrid 还支持 `discovery.sources[].type=adapter`。
- 账本：`--db` 指向的 SQLite 文件，记录任务、工作项、状态、尝试次数和失败分类。
- 输出：`<out-root>/<task-id>/` 下有 `task-result.json`、`products.jsonl`、`urls.csv`、`events.ndjson`、`requests.ndjson` 等运行时产物；product 任务另有 `app-run/` 和 `export/`。`requests.ndjson` 是抓取尝试遥测，默认上限 200,000 行或 64 MiB，不进入导出 zip。
- 当前是单进程运行时；静态 HTML、浏览器渲染、SQLite 租约、资源回收、`load_more`／`infinite_scroll` 和 hybrid adapter discovery 已接入；跨进程资源配额和 adapter 浏览器实例回收未接入；跨机租约为 v1 外。

## 控制面（submit / worker / pause / resume / cancel）

- `submit` 只创建 `QUEUED` 任务，不启动执行；`worker` 常驻读取账本中的 `QUEUED` 任务。
- `worker`／`serve` 的 `--max-browser-tasks` 限制每个 worker 进程同时运行的 browser／hybrid 任务数（默认 1，0 表示不限制）。同一 SQLite 账本上的多个 worker 通过 `browser_slot` 行协调到同一上限；跨机配额为 v1 外。
- `pause` 把 `RUNNING` 改为 `PAUSING`；runner 停止派发新工作，等在途结清后写 `PAUSED`。
- `cancel` 把 `RUNNING`／`PAUSING` 改为 `CANCELLING`；runner 等在途结束，拒绝迟到结果，写 `CANCELLED`。`DRAFT`／`QUEUED`／`PAUSED` 直接进入 `CANCELLED`。
- `resume` 把 `PAUSED` 改回 `QUEUED`，由 `worker` 重新领取；不恢复浏览器内存或旧会话。
- 状态转移校验在 `TaskStore.request_*`，不在 CLI 或页面里重复实现；非法转移和未知任务返回 2。
- `worker` 默认获取 `<db>.worker.lock` 单实例锁；锁由操作系统在进程退出时释放，残留锁文件不会阻止下次启动。加 `--allow-multi-worker` 后跳过该锁，多个 worker 进程通过任务租约共享同一账本。
- 任务领取是原子的：`claim_tasks` 把 `QUEUED` 改为 `RUNNING` 并递增 `lease_token`；同一任务同一时刻只有一个持有者。心跳默认每 `min(5, ttl/3)` 秒续约；租约过期后，任意 worker 的对账扫描会把 `RUNNING` 放回 `QUEUED`、把 `PAUSING` 结清为 `PAUSED`、把 `CANCELLING` 结清为 `CANCELLED`。
- 旧持有者继续写会命中 `LeaseLostError`：`update_task`、`add_item`、`claim_items`、`mark_item` 和 `reconcile_task` 都支持同一事务内的租约校验。恢复时还会丢弃未被账本 `DONE` 工作项确认的 `products.jsonl` 尾行。
- 同进程 A20 已覆盖：同域两任务并行，暂停／取消一个，另一个继续并保持独立输出；同域请求共用限速器。
- 跨进程任务领取、过期接管和旧写拒绝已有测试；真实浏览器实例配额和跨进程资源配额仍未实现；跨机租约为 v1 外。
- 证据：`tests/test_control.py` 覆盖状态转移、启动对账和单实例锁；`tests/test_control_flow.py` 覆盖暂停结清、恢复、取消拒收迟到结果、`run_forever`、心跳续约、双 worker 单任务和过期接管；`tests/test_lease.py` 覆盖跨进程原子领取、过期回收、旧写拒绝和旧库迁移；`tests/test_resources.py` 覆盖进程／目录回收和租约令牌隔离。

## 租约与资源回收

- `TaskStore.claim_tasks(owner, limit, ttl_seconds)` 在 `BEGIN IMMEDIATE` 中领取任务，返回带 `lease_token` 的 `Lease`；重复调用不会把同一任务发给两个 worker。
- `renew_lease` 只在租约尚未过期且持有者、令牌和状态都匹配时续期；过期后不能“复活”，必须由对账重新排队。
- `settle_expired_tasks` 只处理租约缺失或已过期的任务，不碰活租约；`RUNNING` 回 `QUEUED` 并重置在途项，`PAUSING` 结清为 `PAUSED`，`CANCELLING` 结清为 `CANCELLED` 并拒收在途结果。
- `TaskRunner` 在每个循环、领取工作项、写结果和收尾前校验租约；写入层再用同一事务的条件更新做二次拒绝，避免旧持有者在新持有者接管后继续写账本。
- `runtime.resources` 提供 `register_process`、`register_path` 和 `cleanup_task_resources`：浏览器 fetcher 登记子进程 PID 和 `browser-profile` 目录，并带当前 `lease_token`；回收时不会碰更新令牌的资源。
- 资源记录存在 SQLite 的 `task_resources` 表，任务结束、取消和过期接管都会触发回收。浏览器路径已用本地 fixture 和真实站点验证正常回收；本机强杀 worker 后，新 worker 接管并杀掉遗留 Chromium、删除 profile 的演练见 `experiments/d07/browser-mercerine/crash_test.py`。

## 构建 harness 适配器

- `harness/` 只服务构建期，不进入采集运行时；执行期仍零 LLM。
- `OpenCodeServer` 在回环地址用随机端口和随机 `OPENCODE_PASSWORD` 启动 `opencode serve`，记录版本并在关闭时回收进程树；`OPENCODE_BIN` 可覆盖可执行文件。构建 server 的 cwd 指向 `work/`，使工作区内的 `.opencode/plugins/` 被发现。server 使用当前 OpenCode 的 provider 配置；构建工作区隔离，但 OpenCode 自身的数据目录尚未按构建强制隔离，当前每次冒烟会删除 session。
- `OpenCodeClient` 封装 ADR 0006 的最小端点：session 创建／查询／删除、prompt、permission 列表／创建／回复、model、interrupt、message、export 和 `/api/event` SSE。
- `OpenCodeHttpAdapter` 实现 `start_build`、`send_prompt`、`continue_prompt`、`stream_events`、`reply_permission`、`pause`／`resume`、`cancel`、`collect_artifacts` 和 `close`；构建会话状态独立于采集任务状态。`continue_prompt` 只用于同一会话的验证修复轮次。
- `BuildService` 管理 v1 单个活动构建：后台事件泵、事件日志、pending／held 权限、暂停后恢复时自动回复 held 权限、取消／关闭和依赖请求委托；这是服务边界，不是构建会话 UI。
- 每次构建在 `sessions/<build_id>/` 下创建 `input/`、`work/`、`out/`、`logs/` 和 `control/`；`control/pause.json` 是 pause-gate 的控制文件，读取失败按暂停处理（fail closed）。`BuildWorkspace.create` 会把 `pause-gate` 插件写入 `work/.opencode/plugins/pause-gate/`；插件在权限 hook 中把暂停期间原本 `allow` 的工具动作提升为 `ask`，并把动作和效果写入 `control/pause-gate.log`。真实 shell 工具冒烟已看到 `shell allow -> ask`。
- 事件归一化把 OpenCode 事件映射为 `phase_changed`、`tool_started`、`tool_finished`、`permission_requested`、`permission_replied`、`message_delta`、`finished`、`error` 等；推理事件只记录 `redacted`，不保存私有推理。
- `DependencyPolicy` 提供基线／allowlist 判定、一次性审批和隔离安装边界：包名、版本和 manager 先校验；`package`／`manager`／`version`／`reason`／`source`／`license`／`scope`／`fallback` 字段原样记录；系统级或未知 manager 返回 `approval_required`，`approved=True` 只放行已显式批准的 build 包。安装只调用显式 build interpreter 的 `pip` 或 `uv pip --python`，不经 shell，并在安装后用 `importlib.metadata` 验证；失败返回 stderr 摘要。
- `DependencyBridge` 是文件桥的 host 侧：轮询 `control/dependencies/requests/`，调用 `request_dependency`，写 `responses/`；暂停时保留请求，取消／关闭时写取消响应，审批超时写拒绝。`BuildService` 为每个构建启动桥，并提供 `pending_dependency_ids`／`reply_dependency` 一次性审批入口；构建会话 UI 仍未实现，审批目前由服务 API 调用。
- `OpenCodeHttpAdapter.request_dependency` 会写 `dependency_available`／`dependency_installed`／`dependency_approval_required`／`dependency_denied`／`dependency_failed` 事件；插件注册和 execute 往返由 `test_dependency_bridge.py` 用假 `@opencode/plugin` 模块验证，真实模型循环中的 `request_dependency` 调用仍待冒烟。
- 真实、无模型的冒烟与结果见 `experiments/harness/README.md`。`BuildService` 已接入 fake adapter 和依赖桥测试；真实模型工具调用／自然完成、站点级构建和 trace 已验证；站点详情已提供详细时间线和验证失败自动修复 1 轮，完整多轮会话 UI 仍未实现。

## Web 服务（serve）

- `serve` 用 FastAPI 托管 `/api/*` 和 `static/`，默认 `127.0.0.1:8765`；非回环 `--host` 必须同时配置访问密钥或已有密钥哈希，浏览器使用登录页和会话 Cookie，命令行 Basic 兼容，并按回环、本机地址／主机名和 `--allow-host` 校验 Host。`--rules-dir` 指向受管规则包目录。
- 默认启动托管 worker，持有 `<db>.worker.lock`。任务槽位取显式 `--max-tasks`、账本保存值或应用默认 1；`--no-worker` 只跳过托管 worker，写接口仍可用，便于另跑 `worker`。
- `--read-only` 用于只读预览：要求账本已存在，不启动 worker，不运行构建启动对账／关闭调度，拒绝所有写请求（403 `READ_ONLY`），并以 SQLite `mode=ro` 加 `PRAGMA query_only=ON` 打开账本。`/api/health` 返回 `read_only=true`、`worker=read-only`、`builds_readable=true`、`builds_available=false`；构建历史可读，构建写操作为 403。

### 只读 API

**健康与系统**

- `GET /api/health`
- `GET /api/system`
- `GET /api/system/metrics`：运行时长、CPU／内存、磁盘、进程组聚合和最近 5 分钟历史。
- `GET /api/system/monitor`：进程组快照、`task_resources` 登记交叉核对（陈旧／树外登记、未登记浏览器计数）、工作负载计数与槽位、异常提示数组。设计见[监视模块设计](../docs/130-监视模块设计.md)。
- `GET /api/system/monitor/storage`：存储扫描缓存结果（品类构成、最大目录与文件；状态 `never`／`scanning`／`done`／`failed`，失败保留上次成功结果并附 `error`）。
- `POST /api/system/monitor/storage-scan`：后台启动一次存储扫描（进行中只返回当前状态），202。
- `GET /api/system/monitor/orphan-profiles`：孤儿浏览器 profile 候选预览（超过 24 小时且无存活租约），只读列清单。
- `POST /api/system/monitor/orphan-profiles/cleanup`：确认后复核判据并删除候选，写清理审计。

**规则与任务**

- `GET /api/rules`
- `GET /api/tasks`：支持 `state`、`task_type`、`site_key`、`include_archived`、`sort`、`order`。
- `GET /api/tasks/{id}`
- `GET /api/tasks/{id}/analysis`：单次运行聚合，支持 `window_seconds`、`bucket_seconds`、`start`／`end` 和 `ETag`。
- `GET /api/tasks/{id}/discovery`：规则声明、实际来源贡献、sitemap 压缩／来源、样例 URL 和数据缺口；只读投影。
- `GET /api/tasks/{id}/items?kind=url|product`：支持 `state`、`order`、`source`、`source_url` 和 `include_description`；返回 `discovered_from`、`parent_url` 与来源分面 `sources`。
- `GET /api/tasks/{id}/csv`：CSV 表格预览；支持 `q`、`field`、`missing`、`sort`、`order`、`limit`、`offset`；返回 `total`、`matched_total`、`facets`、分页行和数据源。
- `GET /api/tasks/{id}/url-status?url=`：当前运行的 URL 采集核查；匹配 CSV 行和工作项，返回 `collected`／`failed`／`excluded`／`pending`／`done_without_row`／`not_found`／`unknown`／`unavailable`。
- `GET /api/tasks/{id}/download/csv|jsonl|summary`：CSV、原始 JSONL 和运行摘要附件。
- `GET /api/tasks/{id}/data-directory`：运行目录路径与可打开原因。
- `GET /api/tasks/{id}/export`

**页面与媒体**

- `GET /api/page-preview?url=&task_id=&source=auto|live|archive`：原网页预览；优先读抓取时存档，实时抓取复用预览出口链并返回清洗 HTML。
- `GET /api/media/image`

**质量反馈**

- `GET /api/tasks/{id}/feedback`
- `GET /api/feedback`
- `GET /api/feedback/{id}`

**构建**

- `GET /api/builds`
- `GET /api/builds/config`
- `GET /api/builds/{id}`
- `GET /api/builds/{id}/messages`
- `GET /api/builds/{id}/events`
- `GET /api/builds/{id}/trace`
- `GET /api/builds/{id}/efficiency`：从构建 trace 生成或读取确定性效率报告；不调用模型，旧构建缺字段时返回部分结果或不可用

**API 描述与事件**

- `GET /api/openapi.json`：暴露 FastAPI OpenAPI；提交快照为 `app/schemas/openapi.json`，用 `python -m uv run --project app python app/tools/export_openapi.py` 重新生成，`tests/test_feedback.py` 会校验快照。前端用 `openapi-typescript` 从 `../schemas/openapi.json` 生成类型，不手写第二份接口契约；生成物不手改。
- `GET /api/tasks/{id}/events`：SSE；连接先发 `snapshot`，再转发 `events.ndjson` 增量，终态发 `end`，断线重连以快照为准。

### 写与操作 API

按操作流程分组，包含清理预览、回收站查询等与写操作相邻的读取接口；纯读资源在上方「只读 API」。

**系统与访问**

- `PUT /api/system/access`
- `POST /api/system/access/token`

**任务**

- `GET /api/workbench/state` 返回轻量状态快照。传入 `node_id` 可只读取一个任务。客户端持有该快照的 `ETag` 时可通过 `If-None-Match` 校验，相同快照返回 `304`。
- `GET /api/workbench/progress` 按重复的 `task_id` 参数批量返回活跃运行的进度，每次最多 100 个 ID。
- `POST /api/workbench/tasks`：新建任务节点；`browser_assist=true` 允许该任务的接入构建和采集运行使用有头浏览器。
- `GET /api/workbench/tasks/{id}/start-preview`：返回启动限额、生效的浏览器模式和提示。
- `POST /api/workbench/tasks/{id}/start`：创建运行或接入构建；规则要求有头但任务 `browser_assist=false` 时返回 `HEADFUL_FORBIDDEN`。
- `POST /api/tasks/{id}/pause`
- `POST /api/tasks/{id}/resume`
- `POST /api/tasks/{id}/cancel`
- `POST /api/tasks/{id}/archive`
- `POST /api/tasks/{id}/restore`
- `POST /api/tasks/{id}/open-directory`：仅回环请求，打开运行数据目录。

**质量反馈**

- `POST /api/tasks/{id}/feedback`：终态或排队／运行／暂停中均可。
- `POST /api/feedback/bundle`：合并预检。
- `POST /api/feedback/{id}/triage`
- `POST /api/feedback/{id}/repair`：可带 `feedback_ids` 合并修复。
- `POST /api/feedback/{id}/rerun`：同一修复构建的关联反馈共用一个复跑；复跑已结束但未成功时可重新创建。

**构建**

- `POST /api/builds/bulk/control`：批量暂停、继续或取消，逐项返回成功、跳过和失败。
- `POST /api/builds/delete-preview`：预检构建删除；返回可删除项、缺失项、工作区大小、续话数和规则版本／反馈引用阻断。
- `POST /api/builds/batch-delete`：永久删除终态且未被引用的构建记录、续话记录和 `out/builds/<build_id>` 工作区；写 `data_cleanups` 审计，不进入回收站。
- `POST /api/builds/{id}/pause`
- `POST /api/builds/{id}/resume`
- `POST /api/builds/{id}/cancel`
- `POST /api/builds/{id}/continue`
- `POST /api/builds/{id}/permissions`
- `POST /api/builds/{id}/dependencies/{request_id}`

**模型池**

- `PUT /api/builds/config/models`
- `DELETE /api/builds/config/models`
- `POST /api/builds/models/check`

**订阅用量**

- `GET /api/subscriptions`
- `POST /api/subscriptions/accounts`
- `PATCH /api/subscriptions/accounts/{id}`
- `DELETE /api/subscriptions/accounts/{id}`
- `POST /api/subscriptions/refresh`
- `GET /api/subscriptions/accounts/{id}/history?hours=24`
- `GET /api/subscriptions/accounts/{id}/models`
- `POST /api/subscriptions/accounts/{id}/models/check`
- `GET /api/subscriptions/opencode`
- `POST /api/subscriptions/opencode/import`
- `POST /api/subscriptions/accounts/{id}/opencode/apply`
- `POST /api/subscriptions/accounts/{id}/opencode/activate`
- `DELETE /api/subscriptions/accounts/{id}/opencode`

支持 OpenCode Go 与 CommandCode GOAT 的 5 小时、每周、每月窗口和重置时间。页面入口是 `/models/subscriptions`，侧栏“规则与设置 → 模型配置 → 订阅用量”。多个账号支持双栏卡片和列表两种视图（选择会记住），窄屏单列；列表视图可勾选多个账号批量刷新或删除。每张卡片/每行可单独刷新、编辑、删除、打开模型目录或展开 24 小时趋势，自动刷新只刷新用量。key 保存在 `<db 目录>/subscriptions/accounts.json`，历史保存在同目录 `history/<account>.json`，最多保留 7 天；接口只返回掩码后的末四位，保存前会调用上游验证，替换 key 会清空该账号历史。`/models` 端点读取供应商公开模型目录，目录本身只作参考，不会加入构建模型池；只有 `/models/check` 会用当前账号发一次最小请求验证模型权限。模型目录里的 `testable`／`test_protocol` 表示能否测试；测试只在用户点击“测试可用性”或“重测”时触发，不会自动测试或巡检。结果保存在同目录 `health/<account>.json`，每个账号、模型和思考档位保留最近一次，最多 7 天，替换 key 或删除账号时清空。CommandCode 的 5 小时、每周和月度额度单位是 credits，不是美元；解析时优先用供应商返回的授予额度，缺少时按套餐 credits 回退（GOAT 70），不会把剩余 credits 直接当美元。DeepSeek V4.1 Flash 的 70 credits 约等于 $100 用量。测试会按模型目录的协议请求供应商，可能消耗少量额度或 credits；详情包含 HTTP 状态、供应商错误、请求 ID、token 用量和尝试记录，完整 key 不会返回。订阅账号还可显式关联本机 OpenCode：从 OpenCode 导入、把面板 key 写入 OpenCode、设为当前或取消关联；写入和激活都要二次确认，不自动执行。构建 harness 启动的 `opencode serve` 与用户 OpenCode 共用凭据库，因此激活后的账号对下一次构建生效；OpenCode 服务地址和密码只在服务端使用，完整 key 不返回浏览器。明文存储与文件权限边界见源码注释。上游请求跟随 `HTTP_PROXY`／`HTTPS_PROXY`／`NO_PROXY` 环境变量；需要代理时在启动服务前设置。

OpenCode Go 账号刷新时还会 best-effort 读取 Console 只读详情：套餐、续费日期、支付方式、工作区、Extra usage 余额和当前 Go 周期的模型标价用量；共享窗口保留官方百分比，模型框显示 `$90.16 / $100` 这类标价用量和模型月限额，不再把 `/go/status` 的归一化共享额度当成模型额度美元。模型用量卡片支持“本周期／近 7 天／近 30 天／近 90 天／自定义”日期范围：90 天导出的每日行保存在快照的 `usage.daily`，本周期保留月限额与百分比，其他范围按 UTC 整日聚合，只显示金额和请求数；自定义范围限制在最近一次导出的可用区间内。模型目录合并订阅开关，未启用模型默认隐藏，测试返回 409 `MODEL_DISABLED`。详情接口失败时只退回百分比，不影响主用量刷新；建议使用受限只读 key（Usage／Models／Billing Read），不要把 All 权限 key 长期保存。

**数据清理**

- `GET /api/workbench/nodes/{id}/cleanup-preview`
- `POST /api/workbench/nodes/{id}/cleanup`：`disposition=trash|purge`。
- `GET /api/tasks/{id}/cleanup-preview`
- `POST /api/tasks/{id}/cleanup`
- `POST /api/tasks/bulk/cleanup-preview`
- `POST /api/tasks/bulk/cleanup`
- `POST /api/workbench/bulk/cleanup-preview`
- `POST /api/workbench/bulk/cleanup`

**回收站**

- `GET /api/trash`
- `GET /api/trash/summary`
- `PUT /api/trash/settings`
- `POST /api/trash/{id}/restore`
- `POST /api/trash/{id}/purge`
- `POST /api/trash/empty`

**规则生命周期**

- `POST /api/sites/{site_key}/rule/retire`
- `POST /api/sites/{site_key}/rule/restore`
- `GET /api/rules/{rule_id}/versions/{rule_version}/cleanup-preview`
- `POST /api/rules/{rule_id}/versions/{rule_version}/cleanup`：旧 `/purge` 保留为彻底删除别名。

**任务克隆**

- `GET /api/workbench/tasks/{id}/clone-preview`
- `POST /api/workbench/tasks/{id}/clone`

### 运行与界面

- 导出 zip 只允许 `products.csv`、`task-result.json`、`records.jsonl` 和 `diagnostics/` 下的排除／失败文件；`partial=true` 才允许导出未结束任务。运行详情页的单项下载走 `/api/tasks/{id}/download/{kind}`：产品运行 CSV 优先读 `products.csv`、缺失时从 `products.jsonl` 生成；发现型运行 CSV 读 `urls.csv`；`summary` 只对终态返回。规则 YAML 复用规则版本源码接口。`POST /open-directory` 只在回环请求下打开运行目录，远程用户使用 `GET /data-directory` 返回的路径自行打开。
- 下载文件名统一为 `{站点域名}-{运行开始时间}-{类型}.{扩展名}`：运行时间取 UTC、格式 `YYYYMMDD-HHmmssZ`，类型为 `products`、`urls`、`summary`、`rule` 或 `run`；同一运行的文件共用前缀，例如 `familidoo.fr-20261202-222641Z-products.csv`、`familidoo.fr-20261202-222641Z-run.zip`。
- 页面支持列表（状态、结果／覆盖、质量异常数）、创建（市场／语言由规则包确定并显示）、详情、控制按钮、计数（7 张主卡 + 完整计数行）、质量异常、商品预览（价格、币种、正文状态、缺失字段、可展开字段来源）、items 和导出；页首显示服务／worker 状态，`QUEUED` 详情显示排队原因；控制请求显示“已受理”，最终状态以账本为准；取消需二次确认。真实案例走查见 `experiments/d08/ui-preview/`（`web-946474de5cf1`，familidoo 6／6、0 失败、0 条质量异常；暂停／恢复／取消、归档／还原、导出和错误提示通过）。
- `frontend/` 构建后由 FastAPI 在根路径提供 React 前端，静态资源挂在 `/assets/`。入口是 `http://127.0.0.1:<port>/workbench`，任务入口是 `/tasks`，构建记录是 `/builds`，订阅用量是 `/models/subscriptions`，回收站是 `/settings/trash`。前端未构建时，`/` 返回 503 `UI_NOT_BUILT`，提示先构建 `frontend/dist`。
- 原网页预览：工作台实时数据、任务详情 CSV、商品／属性弹窗、运行日志、请求日志、失败样例、缺口样本、结果验收和建议入口的商品页链接支持应用内浮动窗口。鼠标悬停约 220ms 弹出“内部窗口预览／新标签页打开”菜单，普通点击按系统设置 `source_link_mode` 执行（默认新标签页），`Ctrl`／`Cmd` 点击保持新标签页；工作台实时数据和 CSV 的商品页链接在 `tab` 模式下是普通新标签页链接，不显示预览菜单。实时数据和 CSV 的缩略图／「图片」入口共用同款菜单，提供“弹窗内预览／新标签页打开原图”，实时数据商品列显示图片 URL 和复制按钮。系统设置和页内“预览设置”的「列表与预览」卡片可改「商品页链接与图片默认行为」。窗口优先显示任务抓取时存档，实时抓取按任务 → 服务 → 系统预览代理 → 直连尝试；站点用 `X-Frame-Options` 或 CSP `frame-ancestors` 禁止内嵌时自动切换清洗后的源码渲染，内嵌页面由浏览器直连。设计见 [`docs/67`](../docs/67-原网页预览与加载策略设计.md)。
- 托管 worker 在服务生命周期内执行 `QUEUED` 任务；服务退出时先停止领取新任务，再等待已启动任务结束。
- `--no-worker` 时创建／启动的任务保持 `QUEUED`，需要另跑 `ecom-crawler worker`；设计门已于 2026-11-22 通过，A16 1280 已于 2026-11-23 验收；四引擎跨浏览器已自验，真实 Safari／读屏未测。
- 证据：`tests/test_web.py` 覆盖健康、规则目录、列表筛选、详情、items 分页、来源字段／筛选、控制转移、归档／还原、SSE、导出白名单、单项下载和运行目录本机/远程分支；`tests/test_run_discovery.py` 覆盖声明／实际来源投影、sitemap 压缩与来源、旧运行缺口、已清理空态和 API 只读；`tests/test_feedback.py` 覆盖质量反馈创建幂等、非终态创建、合并预检、查询／筛选、分诊和 422 envelope；`tests/test_page_preview.py` 覆盖原网页 URL／出口、X-Frame-Options／CSP、HTML 清洗、存档和 API 错误；`tests/test_workbench.py` 覆盖目录/任务定义、启动运行映射、最近任务、非终止移除 409、恢复、定义属性编辑、同级排序和历史运行加入；`tests/test_target.py` 覆盖站点解析、入口判定与“旧批次表/列必须消失”的 schema 断言；`tests/test_run_config.py` 覆盖运行配置读取／保存、定义同步、预算耗尽原地续采、导航重置、工作台启动策略、预算硬上限和跨重启计时。任务页的筛选、导出、归档和反馈逻辑由 `src/features/tasks/task.test.ts` 与浏览器实机走查覆盖；运行配置页签由 `src/features/workbench/WorkbenchRunConfigPanel.test.tsx` 覆盖；搜索框一键清空由 `src/components/ui/SearchInput.test.tsx` 和工作台页面测试覆盖。

## 输入契约

`--run-dir` 至少包含 `task.json` 和 `candidates.jsonl`。

### task.json

| 字段 | 要求 |
| --- | --- |
| `task_id`、`plan_id`、`plan_version` | 非空；对应当前任务与方案版本 |
| `market`、`locale` | 非空；候选记录未单独给出时作为默认值 |
| `state` | `FINISHED` 或 `CANCELLED` |
| `stop_reason` | `docs/09` 的枚举；`CANCELLED` 必须配 `USER_CANCELLED` |
| `started_at`、`finished_at` | 非空 |
| `counts.discovered_urls` | 任务内唯一业务网址数；不得小于商品候选数 |
| `counts.pending_navigation_entries` | 尚未访问的导航网址数；大于零时结果不能是 `COMPLETED` |
| `counts.pending_products` | 尚未处理的商品候选数；默认 0 |
| `coverage` | 可选；缺省为 `UNKNOWN`，有分母时必须给出 `denominator` |
| `business_acceptance` | 可选；缺省为 `NOT_REVIEWED`，用户验收不覆盖系统停止原因 |
| `runtime` | 可选；默认 `llm_calls=0`、`raw_pages_retained=false` |
| `limitations`、`synthetic_example` | 可选；原样保留 |

`counts` 中的字段也可以放在顶层；`task_type` 缺省为 `product`。

### candidates.jsonl

每行一个 JSON 对象。完整的 docs/示例形状可直接使用；`price.variants`、`price.candidates`、`description.blocks` 和 `sales_unit` 是可选扩展。

| 字段 | 要求 |
| --- | --- |
| `source_url` | 必填；`http`／`https`，不含凭据；去 fragment 后用于去重 |
| `name` | 必填；只清理来源主机等价后缀，不猜删品牌词 |
| `price.amount` | 与 `price.currency` 一起构成主报价；支持数字或带符号／千位符的字符串 |
| `price.variants` | 可选；取最低正价变体（含缺货有价），合并变体选项，并在内部记录保留变体级价格／库存／SKU |
| `price.candidates` | 可选；按 `label` 标记 `displayed`／`pretax`，取较小正价 |
| `price.tax_basis` | `INCLUSIVE`、`EXCLUSIVE`、`NOT_SPECIFIED` 或 `UNSPECIFIED` |
| `primary_image_url` | 必填；相对路径按 `source_url` 解析；占位图不算主图 |
| `description_html`／`description_format` | 二选一或同时给出；`html` 走白名单清洗，`text` 转段落 HTML |
| `description` | 可选嵌套形式：`html`、`text`、`format`、`status`、`partial_reason`、`missing_reasons`、`blocks` |
| `description_status` | 必填；`COMPLETE`、`PARTIAL`、`SUMMARY_FALLBACK`、`NOT_PROVIDED`、`FAILED`；不从正文内容自动推断 |
| `categories` | 字符串或字符串数组；过滤 Home／Shop／Women 等根／频道／人群层级，保留 `Clothing` 等有意义的商品分类层级 |
| `brand` | 可空；不把店名或域名当品牌 |
| `options` | 维度和值数组；数量组、价格差值和空值会被移除 |
| `availability` | 可确认的库存状态；`OnlineOnly`／`InStoreOnly` 只作观察值，不映射为库存 |
| `sales_unit` | 可选；有正文且正文未包含时在开头补独立段落，不重复、不从控件推算 |
| `market`／`locale` | 可选；`market` 与任务不一致时进入排除流 |
| `extracted_at` | 可选；缺省用任务的 `finished_at` |

示例：

```json
{"source_url":"https://shop.example/products/shirt","name":"Example Shirt","price":{"amount":"29.00","currency":"GBP","tax_basis":"INCLUSIVE"},"primary_image_url":"/images/shirt.jpg","description_html":"<p>A shirt.</p>","description_status":"COMPLETE","categories":["Shirts"],"brand":"Example","options":[{"name":"Size","values":["S","M"]}],"market":"GB","locale":"en-GB","availability":"IN_STOCK"}
```

## 输出契约

| 文件 | 内容 |
| --- | --- |
| `products.csv` | `docs/02` 的固定 9 列，UTF-8，无 BOM |
| `task-result.json` | `docs/09` 的任务结果、计数、覆盖、业务验收和 `quality_exceptions` |
| `records.jsonl` | 内部规范化记录；含变体级价格／库存／SKU 和字段来源，CSV 是它的 9 列投影 |
| `diagnostics/excluded.jsonl` | 业务排除记录，保留 `source_url`、`reason` 和观察价 |
| `diagnostics/failed.jsonl` | 技术失败记录，保留 `source_url`、`reason` 和明细 |
| `requests.ndjson` | 抓取尝试遥测，保留开始时间、尝试次数、引擎、状态、耗时、字节和错误；有行数／字节上限，不进入导出 zip |

CSV 对以 `=`、`+`、`-`、`@` 开头的文本单元格加单引号，防止表格软件公式注入；机器消费时需要按约定还原。

## 归类规则

排除流（业务排除，不进入有效集）：

- `MISSING_PRICE`、`NON_POSITIVE_PRICE`、`INVALID_PRICE`、`AMBIGUOUS_PRICE`
- `DUPLICATE_SOURCE_URL`
- `MARKET_MISMATCH`

失败流（技术或方案错误，不进入有效集）：

- 来源网址、名称、币种、主图缺失或非法
- 占位图
- 描述状态冲突、部分描述缺 `partial_reason`
- `missing_reasons` 与实际字段冲突
- 选项、分类、字段来源等形状错误

任务级 `outcome` 按 `docs/09` 从计数和停止原因推导：仍有待处理或技术失败为 `PARTIAL`；零有效且存在失败或环境／方案／访问错误为 `FAILED`；用户取消为 `CANCELLED`；其余为 `COMPLETED`。零有效但全部为业务排除时仍可为 `COMPLETED`，报告必须说明原因。

## D02 验收映射

| 场景 | 自动化证据 |
| --- | --- |
| A01 正价／零价／无价 | `test_pipeline.py::test_non_positive_and_missing_prices_are_excluded`、`test_normalize.py::PriceTests` |
| A02 变体最低价与选项 | `test_pipeline.py::test_variants_choose_lowest_positive_and_keep_options` |
| A03 税价与市场 | `test_pipeline.py::test_tax_candidates_choose_smaller_public_price`、`test_market_mismatch_is_excluded` |
| A04 完整正文与摘要 | `test_normalize.py::test_clean_html_preserves_tables_and_lists`、`test_summary_fallback_is_marked` |
| A05 复杂部分描述 | `test_normalize.py::test_partial_requires_reason`、`test_pipeline.py::test_quality_exception_lists_partial_and_missing_fields` |
| A06 HTML 与裸文本 | `test_normalize.py::test_plain_text_is_wrapped`、`test_csv_contract.py::test_nine_columns_and_text_escaping` |
| A07 主图／分类／品牌／单位 | `test_normalize.py::test_placeholder_image_detection`、`test_categories_drop_generic_levels_and_duplicates`、`test_pipeline.py::test_sales_unit_is_added_once_to_description` |
| A14 导出保真 | `test_csv_contract.py::test_nine_columns_and_text_escaping`、`test_export_run_writes_task_result_with_escaped_json` |
| A18 基础字段与分块描述 | `test_normalize.py::test_blocks_split_product_copy_relations_and_policy`、`test_availability_channel_values_are_not_stock`、`test_pipeline.py::test_missing_brand_reason_conflicts_with_present_brand` |
| 合成示例回归 | `test_golden_examples.py::test_examples_reproduce_csv_and_task_result` |

## D04 执行器证据

真实站点运行产物（CSV、结果 JSON、截图）在仓库外证据库；下面引用的是实验说明和规则目录。

- `test_execution.py::test_fixture_rule_runs_and_exports`：本地 HTTP fixture，规则 → 2 商品采集 → 账本 → D02 导出。
- `test_execution.py::test_cli_run_command`：同一 fixture 走 `ecom-crawler run`。
- `tests/test_browser.py`：本地 JS 商品页，静态 HTML 不含名称／价格，浏览器渲染后 1／1 有效；断言 task result 的浏览器字段、导出 CSV、资源表清空、profile 删除和 PID 退出。
- `tests/test_browser_actions.py`：本地追加型列表，`load_more` 与 `infinite_scroll` 各 6／6；非法 schema 版本和静态 navigation 被拒绝。
- `tests/test_hybrid.py`：fake adapter + 本地商品页，覆盖 hybrid discovery → 3／3 商品导出、discovery URL 列表、adapter 失败和 entrypoint 校验。
- `experiments/d04/production/README.md`：`familidoo` 6 商品、7 请求、7 秒，CSV 与 D05 字节一致。
- `experiments/d07/browser-mercerine/`：mercerine 首页 503 挑战壳，浏览器渲染后 3／3 商品（EUR）；同一浏览器会话；强杀 worker 后新 worker 接管，遗留 Chromium PID 终止、profile 删除、资源表清空，任务重跑完成。
- `experiments/d07/browser-listing/`：`scrapingcourse.com` 公开练习页，`load_more` 1 次点击后 24 条、`infinite_scroll` 2 次滚动后 36 条，均取前 15 个商品、15／15 有效。

## 已知限制

- 当前有 T1 契约／单元测试和本地 HTTP fixture 集成；D03／A08／D04 有真实站点证据，但不是 T4 生产验收。浏览器路径另有本地 JS fixture、mercerine 真实站点和强杀接管证据。
- `runtime/`、`executor/` 从 R06 抽取；静态和浏览器两类 fetcher 共用同一 runner，浏览器任务逐条串行执行。租约和资源登记已支持多 worker 进程，但浏览器实例配额未接入；跨机租约为 v1 外。控制面支持暂停／恢复／取消。
- 浏览器 `load_more`／`infinite_scroll` 只支持追加型列表；内部滚动容器（`container`）已有本地 fixture（6／6）。虚拟列表不扩声明式 primitive，走 hybrid adapter：adapter discovery 已接入并有本地端到端 12／12；更复杂的内部滚动、任意点击序列和表单提交未实现。
- `run` 已接入 SQLite 任务账本；`export` 仍可独立使用 `task.json` + `candidates.jsonl`，不依赖账本。
- `description.blocks` 的 `kind` 由提取端标注；本层不按关键词猜测政策或适配区块。
- `description_status` 必须由提取端显式给出；本层不从正文长度或选择器命中情况推断完整／未提供。
- 单一分隔符后三位数字的价格必须带 `locale` 才能判定；缺省时按 `AMBIGUOUS_PRICE` 排除，不猜。
- `discovered_urls`、待处理数和导航数由调用方或运行时提供；导出层不构造全站分母。
- `outcome` 是推导值，不接受调用方直接覆盖。
- `schemas/` 目前随仓库分发，尚未打进 wheel；安装包与 schema 分发在 R14 处理。
- 任务工作台已实现并验收；任务节点直接拥有规则、运行和接入状态，批次对象与批次目录已删除。构建 Agent 从任务节点启动，一次一个构建；验证失败默认自动修复 1 轮，失败后可手动继续同一会话，真实模型修复构建与手动继续已于 2026-11-24 走查；自动修复轮次只在自身后续运行成功时标记已解决。构建记录列表／详情已展示多轮修复、审批和 trace。任务详情已提供思考／工具／文本合并的详细时间线；trace 默认不含 reasoning，只有显式开启才保留。`frontend/dist/` 不提交，部署前需 `npm run build`；Node 使用 24（仓库根 `.nvmrc`，CI 与本地同一大版本）。
