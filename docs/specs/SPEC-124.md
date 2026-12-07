---
title: 代理监控与出口控制
spec_id: SPEC-124
document_type: spec
status: implemented
owner: OpenCode
design: ../124-代理监控与出口控制设计.md
visual_review: 2026-12-07 1280/390/320
updated: 2026-12-07
---

# SPEC-124：代理监控与出口控制

> **状态（2026-12-07）**：P0/P1 已实现；同日修正实例切换断点和表格复用，待项目方重新验收。已交付本机 mihomo 实例发现、只读快照、Webshare 池按国家/地区分组与账号统计、原生高频控制、连接表、Webshare 设置与手动实例；应用接管的 Webshare 国家分组实例（T-05）和 metacubexd 自托管与 iframe（T-06）在 P1 验收后继续。v2rayN 只预留适配层，不在本切片实现。

## 用户结果

操作者在顶级「代理」页能看到本机所有可用的 mihomo 出口：哪些实例在线、各自监听哪些端口、哪个 listener 对应哪个国家/分组、当前选中哪个节点、订阅是否新鲜、流量和活动连接如何。Webshare 池按全部、美国、欧洲、英国、德国、法国、意大利、西班牙和其他分组展示，能看到账号套餐、带宽、请求和失败统计，并在应用接管的 Webshare 实例上切换国家分组。高频动作在原生页完成；配置编辑、日志和完整面板操作通过内嵌 metacubexd 完成。所有凭据只在服务端使用，前端、日志、偏好导出和证据都不出现明文。

## 非目标

- 不支持非回环 controller、远程 mihomo 或云面板。
- 不管理系统代理、TUN、DNS、内核安装或版本升级。
- 不自动为任务选择出口，不按站点或币种自动切换代理组。
- 不实现 v2rayN 的配置发现、日志解析或进程控制；只保留 provider 适配接口和文档。
- 不自动更新 metacubexd 或 mihomo。
- 不直接改写 learnProxy 生成的 `*.generated.yaml`；不取消 learnProxy 指纹。
- 不把 Webshare API key、名单 URL、代理账号口令或 controller secret 写入规则、日志、API 响应、偏好导出或证据包。
- 不在 v1 join 任务运行与 listener 的绑定展示。

## 前置与现状

- 现有任务代理只保存一个 URL；运行分析展示代理入口和请求速度，不读取 mihomo 成员分布（[59](../59-任务运行分析Tab设计.md)）。
- 本机 4 个 mihomo 实例、Webshare API 字段、learnProxy 指纹和 metacubexd 构建已按设计文档“当前事实”段核对；实现时以实际环境为准。
- 系统设置已有资源、访问、采集、显示和数据工作区；顶级导航是工作台、任务、构建记录、模型配置、系统设置。
- 前端契约要求复用 `DataTable`、`Badge`、`MetricStrip`、`Section`/`Panel`、`EmptyState`、`InlineNotice`、`ConfirmActionDialog`、`DropdownMenu`、`SearchInput` 等组件；新增第三方 UI 需要评估和确认（[120](../120-前端开发契约.md)）。
- learnProxy 的 `render_profile.py` 使用指纹区分未生成、已同步、被手改和需重渲染；模板已有 `external-controller-cors`，没有 `external-ui`。
- metacubexd 当前 `gh-pages` 构建约 8.1 MB / 163 文件，`baseURL` 为 `./`，可由 mihomo `external-ui` 托管。

## 已确认

- 2026-12-07 项目方确认：新增顶级「代理」页，路由 `/proxies`。
- 2026-12-07 项目方确认：实例自动发现 + 手动补充；只接受回环 controller。
- 2026-12-07 项目方确认：v1 监控深度为完整控制，但原生页只做高频动作，完整控制交给 metacubexd。
- 2026-12-07 项目方确认：Webshare 池按国家/地区分组，至少包含美国、欧洲、英国、德国、法国、意大利、西班牙；提供 API key 配置入口，显示账号和套餐统计。
- 2026-12-07 项目方确认：应用接管 Webshare 实例，生成国家分组和 listeners；直接切换分组通过 mihomo 控制 API。
- 2026-12-07 项目方确认：应用安装 metacubexd 静态资产；learnProxy 通过模板片段接入 `external-ui`；应用不直接改 learnProxy 生成物。
- 2026-12-07 项目方确认：learnProxy 保留指纹并模板化，不通过 `--force` 绕过。
- 2026-12-07 项目方确认：Webshare URL/API key 与 controller secret 使用仓库外私有配置或环境变量；不写应用数据库明文。

## 约束与 Oracle

- controller 只接受 `localhost`、`127.0.0.0/8`、`::1`；非回环地址拒绝。
- controller secret 只从运行时配置读取，只在内存中使用；API 响应、日志、trace、审计和偏好导出不得出现明文。
- Webshare API key、名单 URL、代理账号口令只存私有配置或环境变量；前端只看到掩码。
- 节点健康必须区分 `alive`、`failed`、`untested`、`disabled`；不能用 `alive=0` 直接推断全部失效。
- 流量速率由 `/connections` 累计值差分计算；页面不可见时停止 5 秒轮询。
- 控制动作必须校验实例、组类型、成员和确认位；危险动作需要确认；写动作审计不含 secret。
- 应用自有 Webshare 配置必须备份、校验、重载/重启失败回滚；不修改 learnProxy 生成物。
- metacubexd 安装必须固定版本、校验 SHA-256、安全解压、保留 LICENSE；iframe 必须跨源隔离，不与应用同源。
- 只读服务不显示写动作，后端写接口继续拒绝。
- 1280/390/320 无页面级横向溢出；iframe 有可用的新标签回退；控制台 0 项目错误。
- Oracle 是后端测试、前端测试、真实 mihomo/Webshare 只读核对、8765 走查、截图和审计摘要，不是实现者自述。

## 接口与行为

### 实例与发现

- `GET /api/proxies/instances` 返回发现结果：`id`、`label`、`kind`、`status`、`version`、`pid`、`mixed_port`、`controller`（掩码）、`config_path`（仅本机可见）、`listener_count`、`last_error`。
- `POST /api/proxies/discover` 立即失效发现缓存并重新扫描；返回新增、移除和不可达实例。
- 进程扫描解析 `-d`、`-f`、`-ext-ctl`、`-secret`；配置目录扫描读取 `mixed-port`、`external-controller`、`secret`、`listeners`；两者按 controller/PID/配置路径去重。
- 控制口不可达时保留实例记录并标记 `offline`，不删除手动登记项。

### 快照

- `GET /api/proxies/instances/{id}` 返回：
  - `instance`：状态、版本、模式、端口、controller、listener。
  - `groups`：类型、当前选中、成员、alive/untested/failed、test_url、interval、strategy。
  - `providers`：节点数、更新时间、subscriptionInfo、freshness。
  - `traffic`：累计下行/上行、速率、活动连接数、采样时间。
  - `errors`：按子查询返回的稳定错误码。
- `GET /api/proxies/instances/{id}/connections?limit=200` 返回活动连接；默认按下载量降序；不返回完整代理地址和 secret。
- 结构查询失败时，流量和版本仍可返回；错误不覆盖整份快照。

### 控制

- `POST /api/proxies/instances/{id}/actions`，请求体包含 `action`、`target`、可选 `confirmation`、`reason`。
- 支持 `select`（Selector 组/节点）、`delay`（节点或组）、`refresh_provider`、`close_connection`、`close_all_connections`、`set_mode`、`apply_config`。
- `select` 只允许目标属于组的 `all`；非 Selector 组返回 `PROXY_ACTION_UNSUPPORTED`。
- `delay` 并发最多 5，单次超时 5 秒；结果写回快照缓存，不伪装成持久数据。
- `refresh_provider` 会消耗订阅流量，必须带 `confirmation=true`；失败保留旧 provider 数据。
- `close_all_connections` 和 `apply_config` 必须带危险确认；后者只允许应用自有 Webshare 配置。
- 动作执行中重放返回 409 `PROXY_ACTION_IN_PROGRESS`；部分成功返回逐项结果，不回滚已成功的 controller 操作。

### Webshare 设置与统计

- `GET /api/proxies/webshare/settings` 返回 `configured`、`api_key_masked`、`download_url_masked`、`outbound_proxy_masked`、`refresh_interval`、`source`（env/private/none）。
- `PUT /api/proxies/webshare/settings` 只接受 API key、名单 URL、出站代理和刷新间隔；写入私有配置，返回掩码；空字符串表示清除。出站代理优先级为私有配置 → `ECOM_WEBSHARE_PROXY` → `ECOM_FETCH_PROXY` → 直连，只用于访问 Webshare API。
- `POST /api/proxies/webshare/test` 只查订阅和账号统计，不拉全量代理；401/402/429/超时返回稳定错误码。
- `GET /api/proxies/webshare` 返回池、分组和账号统计；分组包含 `all/us/eu/gb/de/fr/it/es/other`。
- `POST /api/proxies/webshare/refresh` 立即拉取名单和统计；失败保留旧数据并返回错误。
- 响应中的代理地址默认掩码；username/password 永不返回。

### 国家分组配置

- `POST /api/proxies/webshare/groups/preview` 返回生成 YAML 摘要、节点数、分组、listener、端口冲突、与当前配置的 diff、校验结果。
- `POST /api/proxies/webshare/groups/apply` 备份、写入、`mihomo -t` 校验、重载或重启；失败回滚。
- 节点命名 `ws-<country>-<nnn>`；组 `WEBSHARE-ALL/US/EU/GB/DE/FR/IT/ES/PROXY`；listener `webshare-all/us/eu/gb/de/fr/es/it`。
- 应用自有配置目录 `proxy/webshare/`；不写 learnProxy 生成物。
- 端口冲突时阻止应用并列出占用者；不静默换端口。
- `mihomo` 二进制找不到时只生成配置并返回命令，不阻塞监控。

### metacubexd

- `GET /api/proxies/metacubexd/status` 返回已安装版本、SHA、共享目录、各实例 `/ui/` 可用性。
- `POST /api/proxies/metacubexd/install` 下载固定版本、校验 SHA-256、解压到 `proxy/metacubexd/<version>/`；失败保留旧版本。
- `GET /api/proxies/instances/{id}/panel` 返回 iframe URL、是否可用、降级原因；不返回 secret。
- 应用自有 Webshare 配置写 `external-ui`；learnProxy 实例提供模板片段，由用户重新渲染。
- iframe 跨源，不与应用同源；局域网访问时显示“仅本机可用”并给新标签回退。

## AC

| 编号 | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | `/proxies` 能发现 4 个本机实例（含没有 PID 文件的 Webshare 实例），显示在线/离线、版本、mixed、controller、listener 数；手动补充和排除生效；非回环 controller 被拒绝 |
| AC-02 | MUST | 实例详情显示分组、当前选中、alive/untested/failed、provider 订阅用量/新鲜度、listener 绑定组/规则、流量和活动连接；secret 不出现在响应 |
| AC-03 | MUST | 流量/连接 5 秒刷新、结构 30 秒刷新；页面不可见停止；实例不可达时保留最后快照并按 5/10/30 秒退避；控制台 0 错误 |
| AC-04 | MUST | Webshare API key 可配置、测试和清除；显示套餐状态、带宽上限/已用、请求数、失败数、最后请求；掩码显示；401/402/429/超时有可读错误 |
| AC-05 | MUST | Webshare 池按 all/us/eu/gb/de/fr/it/es/other 分组，显示总数、有效数、最后验证、城市/ASN 分布；不返回账号口令或完整地址 |
| AC-06 | MUST | 原生页可切换 Selector 组/节点、单节点/整组测速、刷新 provider、关闭单条/全部连接、切换模式；危险动作有确认；只读服务隐藏并拒绝 |
| AC-07 | MUST | 应用接管的 Webshare 配置可预览、备份、`mihomo -t` 校验、重载/重启和失败回滚；端口冲突阻止；不修改 learnProxy 生成物 |
| AC-08 | MUST | 应用配置生成后存在 WEBSHARE-* 国家组和 listeners；切换 WEBSHARE-PROXY 会改变 webshare-all 出口；单国 listener 可直接作为任务代理；切换结果写审计 |
| AC-09 | MUST | metacubexd 固定版本安装、SHA 校验、安全解压、保留 LICENSE；各实例 `/ui/` 可用性可检测；iframe 跨源可用；局域网不可用时显示降级；secret 不预填、不日志 |
| AC-10 | MUST | learnProxy 指纹保留；模板新增 `external-ui` 可选配置；`render_profile.py --check` 通过；应用不直接改 `*.generated.yaml` |
| AC-11 | MUST | controller secret、Webshare API key、名单 URL、代理口令不出现在前端、日志、trace、审计、偏好导出和证据包 |
| AC-12 | MUST | 1280/390/320 无页面级横向溢出；1280 起左侧实例列表可见，窄屏用下拉；分组/监听/连接/订阅/Webshare 使用标准列表块，1280 表格模式、表头相对容器偏移 0 且不压首行、列 x/宽度对齐，390/320 卡片；页签、确认框、iframe 回退可用键盘完成；状态不只靠颜色 |
| AC-13 | MUST | 后端 `api`／`ruff`／OpenAPI、前端 `lint`／`typecheck`／`test`／`format:check`／`design:check`／`build`、`scripts/check_ui_geometry.py` 通过；8765 实际入口走查和截图审阅通过 |
| AC-14 | MUST | 只读服务不显示写动作，所有写接口拒绝；未配置 Webshare、未安装 metacubexd、实例离线都有明确空态/错误态 |
| AC-15 | SHOULD | v2rayN 适配接口和文档就绪；不实现配置解析和进程控制，不影响 v1 的 mihomo／Webshare 路径 |
| AC-16 | MUST | 代理页列表统一由 `components/ui/ListTable` 组合 `DataTable`，具备列宽、列显隐、密度、排序和默认 `top-0`；页面不再只拿 `DataTable` 手拼工具条；构建/任务列表迁移另列后续任务 |
| AC-17 | MUST | 页面级页签为 `mihomo 实例` 和 `代理池`；Webshare 不追加在实例页下方；代理池按 `provider` 注册供应商，当前 Webshare，新增供应商不新增顶级页签 |
| AC-18 | MUST | 实例发现、实例详情和 Webshare 池加载显示旋进动画、当前动作和对象；不只放空白或无文案骨架；刷新保留旧数据并标注更新中 |
| AC-19 | MUST | 实例列表宽度可拖拽、键盘调整、双击/Enter 还原并持久化；有最小/最大宽度和主内容最小宽度，1280 下调整后详情仍保留表格布局；窄屏堆叠且不显示拖拽把手 |
| AC-20 | MUST | Webshare 普通读取复用节点缓存，只刷新套餐/带宽/请求；只有“重新拉取节点”才请求完整节点列表；单节点可用性测试按用户点击发起，返回延迟/出口 IP，不泄露账号口令 |
| AC-21 | MUST | 节点凭据只保存在服务端内存，`build_pool` 和 API 响应不含用户名/密码；重新拉取节点后旧凭据被清空，旧节点测试返回 404 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 领域模型、发现与 mihomo 客户端 | OpenCode | `app/src/ecom_crawler/proxy/**`、`app/src/ecom_crawler/web/app.py` 的代理路由、`app/tests/test_proxy_monitor.py`、`app/schemas/openapi.json` | 任务运行/构建/规则/验证/采集执行器 | 设计确认 | AC-01～AC-03 的后端部分 | `python -m uv run --project app --extra dev --frozen python app/tests/run.py api`、`ruff check app` | 单测计数、OpenAPI 快照 | IMPLEMENTED |
| T-02 Webshare 客户端、私有设置与分组 | OpenCode | `app/src/ecom_crawler/proxy/webshare.py`、`app/src/ecom_crawler/proxy/settings.py`、`app/tests/test_proxy_webshare.py` | mihomo 控制动作、learnProxy 产物 | T-01 的模型 | AC-04、AC-05、AC-11 | 后端单测、fixture、真实只读核对 | 账号统计和分组计数 | IMPLEMENTED |
| T-03 只读 API 与代理页壳 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/frontend/src/features/proxies/**`、`app/frontend/src/app/router.tsx`、`SidebarNav.tsx`、`commands.tsx`、对应测试 | 现有工作台/任务/构建页面行为 | T-01、T-02 的接口契约 | AC-02、AC-03、AC-05、AC-12、AC-14 | 前端单测、lint/typecheck、1280/390/320 | 页面截图和 API 摘要 | IMPLEMENTED |
| T-04 原生高频控制 | OpenCode | `app/src/ecom_crawler/proxy/actions.py`、`app/src/ecom_crawler/web/app.py`、`app/frontend/src/features/proxies/**`、对应测试 | 配置生成、learnProxy 产物 | T-03 | AC-06、AC-11、AC-14 | 后端单测、controller fixture、只读拒绝 | 动作结果和审计摘要 | IMPLEMENTED |
| T-05 Webshare 实例配置生成（P2 后置） | OpenCode | `app/src/ecom_crawler/proxy/webshare_config.py`、`app/src/ecom_crawler/proxy/supervisor.py`、`app/tests/test_proxy_webshare_config.py` | learnProxy `*.generated.yaml`、其他实例配置 | T-02 | AC-07、AC-08 | 配置 golden、`mihomo -t`、临时端口重载/回滚 | 配置 diff、审计、回滚记录 | PLANNED |
| T-06 metacubexd 安装与 iframe（P3 后置） | OpenCode | `app/src/ecom_crawler/proxy/metacubexd.py`、`app/frontend/src/features/proxies/**`、`app/tests/test_proxy_metacubexd.py`；learnProxy 的 `templates/spider_lb.template.yaml`、`render_profile.py`、`templates/spider_lb.profiles*.json`、`tests/**`、`README.md` | 学习仓库的指纹政策；应用同源托管 | T-03、T-05 | AC-09、AC-10 | 安装 fixture、SHA 校验、iframe 走查、learnProxy 单测/`--check` | 版本/SHA、截图、learnProxy 测试 | PLANNED |
| T-07 验证、文档与 8765 走查 | OpenCode | 本 spec、`docs/124`、`docs/20`、`docs/37`、`docs/59`、`docs/120`（如确需）；共享文件由协调者更新 | `docs/15`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md` | T-01～T-06 | AC-13 和真实入口验证 | 全部校验命令、8765、证据落盘 | 测试计数、截图、证据路径 | IMPLEMENTED |
| T-08 v2rayN 适配（后置） | OpenCode | `app/src/ecom_crawler/proxy/provider.py`、设计文档、spec | v2rayN 实现 | v1 收口 | AC-15 | 接口单测/文档评审 | 接口文档 | PLANNED |
| T-09 实例切换、列表复用与加载性能 | OpenCode | `app/frontend/src/features/proxies/**`、`app/frontend/src/components/ui/ListTable.tsx`、`ListTable.test.tsx`、`app/frontend/src/components/ui/Tabs.tsx`、`Tabs.test.tsx`、`app/frontend/src/components/ui/LoadingState.tsx`、`LoadingState.test.tsx`、`app/frontend/src/components/ui/SplitPane.tsx`、`SplitPane.test.tsx`、`app/src/ecom_crawler/proxy/**`、`app/src/ecom_crawler/web/app.py` 代理路由、`app/tests/test_proxy_*.py`、`app/schemas/openapi.json`、`scripts/check_ui_geometry.py`、本 spec、`docs/120`、`docs/35`、`docs/30`、`docs/23`、`docs/124`、`app/README.md` | 任务运行/构建/规则/采集执行器 | T-03、T-04 | AC-12、AC-13、AC-16～AC-21 | 后端代理测试、前端 `verify`、几何脚本、1280/390/320 截图审阅 | 截图、`geometry.json`、测试计数、真实节点测试 | IMPLEMENTED |

## 共享文件

`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；完成实现后由负责人回报测试计数、8765 入口和证据路径。

## 停止条件

- 需要支持非回环 controller、远程面板或云服务：停下，另立设计。
- 需要自动为任务选择出口或自动按国家切换：停下，先确认业务口径。
- 需要直接改写 learnProxy 生成物、取消指纹或使用 `--force`：停下，先确认 learnProxy 模板/清单方案。
- 需要把 metacubexd 与应用同源托管或由后端反代 controller：停下，重新评估安全边界。
- 需要把 Webshare API key、名单 URL 或代理口令写入数据库、日志或导出：停下，先确认存储方案。
- `PUT /configs` 无法支持 listener/group/proxy 变更，需要频繁 stop/start 或明显中断：停下，先评估重载方案和用户影响。
- 同一失败重复两次、并行改动冲突或范围扩大：停下报告，不覆盖。

## 验证记录

实际执行（2026-12-07）：

- 后端：`api` 332 项通过；`api -k Proxy` 33 项通过；`ruff check app` 通过；OpenAPI 快照已重生成。新增用例覆盖实例发现、控制器/订阅客户端、国家分组、节点健康、脱敏、路由、只读拒绝、手动实例 secret 保留、Webshare 清除 API key、离线实例 overview 跳过快照、缓存节点只刷新用量和单节点测试凭据边界。
- 前端：100 个测试文件 633 项通过（`npm run verify`）；`lint`、`typecheck`、`design:check`、`format:check`、`build` 通过。`ProxiesPage` chunk 约 48.01 kB raw／14.67 kB gzip；主包 448.77 kB raw／139.85 kB gzip，无 500 kB 警告。
- 几何：`scripts/check_ui_geometry.py --require-tables` 在 1280x900／390x844／320x720 跑 5 个代理路径（4 个实例详情视图 + `tab=pools`），15 项通过；1280 四个详情表和代理池表均渲染，表头相对容器偏移 0、列 x／宽度对齐；390／320 无表格、无页面横向溢出。
- 8765 实际入口：页面级页签 `mihomo 实例` / `代理池` 可用；实例页发现 4 个在线实例和 1 个离线配置（spider_lb_sticky），1280 起左侧实例列表可见；代理池页不再拼接在实例页下方，只有 Webshare 供应商面板，100/100 有效，分组 all/us/eu/gb/de/fr/it/es/other 正确；API key 与出站代理保存在仓库外私有配置并只显示掩码。
- 交互：`SplitPane` 真实拖拽 240→280px、localStorage 持久化、双击还原 240px；键盘 ArrowRight/Enter 同样生效。延迟 overview／实例详情／webshare 请求后，`LoadingState` 显示旋进动画、动作和对象，不是空白等待。
- 加载性能（2026-12-07）：`overview` 首次 4.6s→2.1s、稳态 1.5s→5ms；`webshare` 首次 8.5s→3.1s、缓存命中 3ms。原因是 overview 串行取所有实例快照且离线实例每次等 controller 超时，webshare 5 个 API 串行；改为线程池并行、跳过离线实例、Webshare 独立请求并发，进程扫描只对命中的进程读 cmdline。实例详情 6ms→2ms，settings 1ms。
- Webshare 缓存分层：节点列表默认复用缓存；普通读取只刷新套餐和用量（2 个请求）。用户点“重新拉取节点”才重下完整节点列表。单节点测试真实请求 `https://api.ipify.org`，实测 1.19s 返回出口 IP；结果不写回 `valid`，只写审计。
- 真实动作：mihomo/ch 的 EU-LB 测速成功，审计 `proxy/audit.ndjson` 记录 `result=ok`；未执行真实切换节点、关闭全部连接或切 global/direct 模式，避免影响当前浏览和任务。
- 证据：仓库外 `C:\repos\ai-ecom-crawler-evidence\workbench\proxy-monitor-20261207\`（`verification.md`、`listtable/` 截图、`geometry.json`、`api-summary.json`、`audit-delay.ndjson`）。

### 视觉验收记录（visual_review）

| 场景 | 截图 | 观察 | 状态 |
| --- | --- | --- | --- |
| 1280 实例页 | `listtable/1280-instances.png` | 页面级页签可见；左侧 5 个实例；可见拖拽把手；15 个分组表格；表头无空白、不压首行；操作列固定在右；页面无横向溢出 | PASS |
| 1280 实例加载 | `listtable/loading-overview.png`、`listtable/loading-detail.png` | 实例发现和详情读取均显示旋进动画、当前动作和对象；不是空白等待 | PASS |
| 1280 池加载 | `listtable/loading-webshare.png` | 代理池加载显示「正在加载 Webshare 池」和读取范围；工具栏保留 | PASS |
| 1280 池缓存与节点测试 | `listtable/1280-pools-node-test.png`、`listtable/1280-node-tested.png` | “重新拉取节点”与普通刷新分离；每行有“测试”按钮；实测节点返回 `1306 ms` 徽标和成功提示；可用性列固定在右 | PASS |
| 1280 监听／订阅 | `listtable/1280-listeners.png`、`listtable/1280-providers.png` | 监听 12 个入口；订阅 3 个 provider，表格容器内横向滚动，操作列固定在右；页面不溢出 | PASS |
| 1280 代理池页 | `listtable/1280-pools.png` | Webshare 独立页签；无实例列表；页面高度约 2071px（不再追加在实例页后）；100/100 有效；工具栏/表格对齐 | PASS |
| 1280 显示选项 | `listtable/1280-display-options.png` | 菜单列出可隐藏列和重置列宽；实开菜单、隐藏并恢复「节点健康」列成功 | PASS |
| 1536 实例页 | `listtable/1536-instances.png` | `2xl` 恢复 controller／mixed／listener 元数据；默认宽度 280px，拖拽把手可见；页面级页签和表格正常 | PASS |
| 390 实例页／代理池 | `listtable/390-instances.png`、`listtable/390-pools.png` | 页面级页签和下拉可见；实例选择退化为下拉；代理池独立页签；无页面横向溢出 | PASS |
| 320 实例页／代理池 | `listtable/320-instances.png`、`listtable/320-pools.png` | 同 390；页签、标题和供应商徽标不裁切，无页面横向溢出 | PASS |

- 控制台：走查期间 0 个项目错误。
- 已知缺口：P2/P3 未实现；其他代理池供应商只预留 `POOL_PROVIDERS` / `provider` 查询和后端适配边界，当前只有 Webshare；局域网与 metacubexd iframe 未验证；真实破坏性写动作未执行；390／320 卡片排序仍使用 `DataTable` 内部的紧凑原生选择器（既有模式）；真实触屏和读屏未测；构建／任务列表迁移到 `ListTable` 另列后续任务；`SplitPane` 的键盘/拖拽已在 Chromium 验证，未测读屏宣布和真实触屏拖拽。
