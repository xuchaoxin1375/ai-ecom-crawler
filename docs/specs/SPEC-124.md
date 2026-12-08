---
title: 代理监控与出口控制
spec_id: SPEC-124
document_type: spec
status: verified
owner: OpenCode
design: ../124-代理监控与出口控制设计.md
visual_review: 2026-12-08 1280/390/320
updated: 2026-12-08
---

# SPEC-124：代理监控与出口控制

> **状态（2026-12-08）**：在 2026-12-07 交付基础上重构代理池页：KPI 改为固定五项（含请求总数/成功率）并补进度条，节点名单改为容器内滚动 + 可调分页，账号设置与 mihomo 配置仍折叠在页面底部；同日加入本计费周期/自动续费、请求汇总和「最近请求」只读弹窗（T-10、T-11），并把 mihomo 节点健康检查默认改为每 24 小时并开放页面配置与手动检查（T-12），T-10～T-12 已通过项目方验收（2026-12-08）。随后新增共享表格选择列，TasksPage、WorkbenchTaskRulesTab 和 Webshare 节点表统一复用，并支持勾选节点或测试当前页的批量详细测试；单节点和批量测试点击后立即弹出结果面板，显示运行进度、实际请求、HTTP 状态、汇总和逐节点明细（T-13），T-13 已通过项目方验收（2026-12-08）。T-14 补充重要动作信息图标、确认框和缓存节点按需读取测试凭据，已通过项目方验收（2026-12-08）。此前已交付本机 mihomo 实例发现、只读快照、Webshare 池按国家/地区分组与账号统计、原生高频控制、连接表、Webshare 设置与手动实例、mihomo 配置预览/应用/回滚和 provider 刷新。T-06 metacubexd 已于同日接入并按验收反馈改为应用同源托管：固定版本安装与 SHA-256 校验、应用内 `/panel/ui/` 静态面板、controller HTTP／WebSocket 回环代理、secret 服务端注入、实例切换自动连接；在线实例全部可用，离线实例不再进入切换器，1280 侧栏 sticky 独立滚动。面板页签已通过项目方验收（2026-12-08，AC-33、AC-34）；随后按二次反馈把面板改为工作区弹窗（T-15、AC-35），已通过项目方验收（2026-12-08）。2026-12-08 新增实例详情「请求日志」页签（T-16、AC-36），已通过项目方验收（2026-12-08）。v2rayN 只预留适配层，不在本切片实现。

## 用户结果

操作者在顶级「代理」页能看到本机所有可用的 mihomo 出口：哪些实例在线、各自监听哪些端口、哪个 listener 对应哪个国家/分组、当前选中哪个节点、订阅是否新鲜、流量和活动连接如何。Webshare 池按全部、美国、欧洲、英国、德国、法国、意大利、西班牙和其他分组展示，能看到账号套餐、带宽、请求和失败统计，并在应用接管的 Webshare 实例上切换国家分组。高频动作在原生页完成；配置编辑、日志和完整面板操作通过工作区弹窗中的 metacubexd 完成。所有凭据只在服务端使用，前端、日志、偏好导出和证据都不出现明文。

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
- learnProxy 的 `render_profile.py` 使用指纹区分未生成、已同步、被手改和需重渲染；模板已有 `external-controller-cors`，2026-12-08 新增可选 `externalUi`／`panelOrigins`。
- metacubexd 当前 Release 构建 `1.278.1`：`compressed-dist.tgz` 2,550,024 字节、161 个文件、`baseURL` 为 `./`，可由 mihomo `external-ui` 托管；`/ui/` 路由只在实例启动时挂载。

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
- metacubexd 安装必须固定版本、校验 SHA-256、安全解压、保留 LICENSE；应用同源托管时只运行固定构建，controller 请求必须经服务端代理，secret 不进入浏览器；同源 JS 可访问应用存储/API 的风险必须记录并接受。
- 只读服务不显示写动作，后端写接口继续拒绝。
- 1280/390/320 无页面级横向溢出；`<768px` 不嵌入 iframe 且有新标签回退；控制台不出现应用同源错误。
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
- 代理池页签首屏调用 `GET /api/proxies/webshare/usage`。页头显式刷新传 `refresh=true` 更新流量。`GET /api/proxies/webshare?nodes_only=true` 只读本地名单，`POST /api/proxies/webshare/refresh?nodes_only=true` 拉取并写入脱敏名单缓存。
- `POST /api/proxies/webshare/refresh` 立即拉取名单和统计；失败保留旧数据并返回错误。
- 响应中的代理地址默认掩码；username/password 永不返回。

### 国家分组配置

- `GET /api/proxies/webshare/config` 返回目标实例、provider 节点数/路径、生成的配置副本、运行配置、`-f` 启动配置、应用状态、备份和「provider 落后」标记；不返回文件内容或口令。
- `POST /api/proxies/webshare/groups/preview` 返回生成摘要、节点数、分组、listener、端口冲突和 `mihomo -t` 校验结果；不写 live 文件。
- `POST /api/proxies/webshare/groups/apply` 备份 `-f` 配置、运行配置和 provider，写 `<home>/webshare-provider.yaml` 与生成配置副本，`mihomo -t` 校验，通过后写 `<home>/webshare.generated.yaml` 和原 `-f` 配置，再用运行配置路径调用 `PUT /configs?force=true`；失败恢复文件和旧运行配置。
- `POST /api/proxies/webshare/groups/rollback` 恢复最近一份可回滚的 live 备份（`-f` 配置、运行配置、provider）并热重载；provider 刷新和 pre-rollback 备份不参与回滚候选。
- `POST /api/proxies/webshare/provider/refresh` 只重写 `<home>/webshare-provider.yaml` 并调用 `PUT /providers/proxies/webshare`，不改变组、端口或主配置。
- 节点命名 `ws-<country>-<nnn>`；组 `WEBSHARE-ALL/US/EU/GB/DE/FR/ES/IT`，全部 `load-balance` + `round-robin` + `use: [webshare]`；listener `webshare-all/us/eu/gb/de/fr/es/it` 绑定 17400–17407。
- provider 和运行配置必须位于目标实例 `-d` home（mihomo 安全路径）；应用数据目录 `proxy/webshare/` 只存生成副本、`state.json` 和 `backups/`；不写 learnProxy 生成物。
- 端口冲突时阻止应用并列出占用者；不静默换端口。
- `mihomo` 二进制找不到时跳过本地校验并显示警告，仍由 controller 校验；控制口重载失败恢复旧配置并返回错误，不静默停止/启动。
- 主配置不含口令；口令只在 0600 provider 文件；应用/回滚/刷新均写审计，不记录 secret 或口令。

### metacubexd

- `GET /api/proxies/metacubexd/status` 返回已安装版本、SHA、共享目录、在线实例的应用面板可用性。
- `POST /api/proxies/metacubexd/install` 下载固定版本、校验 SHA-256、解压到 `proxy/metacubexd/<version>/`；失败保留旧版本。
- `GET /api/proxies/instances/{id}/panel` 返回应用托管 panel URL、是否可用、降级原因；不返回 secret。
- `GET /api/proxies/instances/{id}/panel/ui/` 同源提供面板壳、`config.js` 和静态资源；`config.js` 预置当前实例的 controller 代理和 `localStorage` 端点。
- `ANY /api/proxies/instances/{id}/controller/{path}` 转发 HTTP 并注入 secret；`WS` 同路径转发 WebSocket，握手校验应用会话后追加 `token`。
- 应用自有 Webshare 配置仍可选写 `external-ui`；learnProxy 实例提供模板片段，由用户重新渲染。两者只影响 mihomo 原生 `/ui/`，应用面板不依赖。
- iframe 与应用同源，controller 不直接暴露给浏览器；局域网访问通过应用会话，不显示“仅本机可用”降级。

## AC

| 编号 | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | `/proxies` 能发现 4 个本机实例（含没有 PID 文件的 Webshare 实例），显示在线/离线、版本、mixed、controller、listener 数；手动补充和排除生效；非回环 controller 被拒绝 |
| AC-02 | MUST | 实例详情显示分组、当前选中、alive/untested/failed、provider 订阅用量/新鲜度、listener 绑定组/规则、流量和活动连接；secret 不出现在响应 |
| AC-03 | MUST | 流量/连接 5 秒刷新、结构 30 秒刷新；页面不可见停止；实例不可达时保留最后快照并按 5/10/30 秒退避；控制台 0 错误 |
| AC-04 | MUST | Webshare API key 可配置、测试和清除；显示套餐状态、带宽上限/已用、请求数、失败数、最后请求；掩码显示；401/402/429/超时有可读错误 |
| AC-05 | MUST | Webshare 池按 all/us/eu/gb/de/fr/it/es/other 分组，显示总数、有效数、最后验证、城市/ASN 分布；不返回账号口令或完整地址 |
| AC-06 | MUST | 原生页可切换 Selector 组/节点、单节点/整组测速、刷新 provider、关闭单条/全部连接、切换模式；危险动作有确认；只读服务隐藏并拒绝 |
| AC-07 | MUST | 应用接管的 Webshare 配置可预览、备份、`mihomo -t` 校验、热重载和失败回滚；端口冲突阻止；provider/运行配置写在 `-d` home，`-f` 配置同步为启动副本；不修改 learnProxy 生成物 |
| AC-08 | MUST | 应用配置生成后存在 WEBSHARE-ALL/US/EU/GB/DE/FR/ES/IT 八个 `load-balance` 组和 17400–17407 八个 listener；单国 listener 可直接作为任务代理，EU listener 在 GB/DE/FR/IT/ES 聚合池内轮询；切换/应用写审计 |
| AC-09 | MUST | metacubexd 固定版本安装、SHA 校验、安全解压、保留 LICENSE；所有在线实例的应用面板可用；controller HTTP／WebSocket 经服务端代理；打开即连接、无需手填地址或 secret；离线实例不进入切换器；`<768px` 新标签回退；secret 不返回前端、iframe URL、localStorage 或日志 |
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
| AC-21 | MUST | 节点凭据只保存在服务端内存，`build_pool` 和 API 响应不含用户名/密码；检测时内存没有凭据可按需从已配置的 Webshare 源重新读取，但仍不写入节点缓存；重新拉取节点后旧凭据被清空，旧节点测试返回 404 |
| AC-22 | MUST | `GET /config` 返回目标/路径/节点数/备份/落后状态；预览不写 live；应用和回滚需确认，失败恢复；provider 刷新只改 provider 文件并调用 provider 刷新接口 |
| AC-23 | MUST | 主配置和 API 不含 Webshare 口令；口令只在目标实例 `-d` home 的 0600 provider 文件；审计只记录哈希、节点数、端口和错误摘要 |
| AC-24 | MUST | 真实出口核对：17401→US、17403→GB、17404→DE、17405→FR、17406→ES、17407→IT；17402 在 EU 池轮询；17401 连续新建连接返回不同出口 IP |
| AC-25 | MUST | 配置卡在 1280/390/320 无页面横向溢出，路径和组表可读；预览显示组/端口/节点数和校验结果；加载显示进度和对象 |
| AC-26 | MUST | 代理池 KPI 固定五项（剩余流量、已用流量、套餐限额、请求、有效节点），请求卡显示总数、成功率和失败数，缺值显示 `—` 且无空单元格；节点名单在窗口内滚动、表头固定，滚动条可见；每页 10/20/50/100 可调，页码和每页条数写入 URL；切换分组或每页条数回到第 1 页；排序覆盖当前分组全部节点后再分页；1440/390/320 页面不横向溢出 |
| AC-27 | MUST | 代理池显示本计费周期起止、计费周期和自动续费；最近请求接口要求 API key，按 `minutes`/`failed_only`/`limit`/`starting_after` 分页，只返回脱敏字段，不返回客户端 IP、目标 IP、认证用户名和完整代理地址；弹窗默认 30 分钟，支持 1/5/10/15/30 分钟、1/6/24 小时和 6 天窗口、仅失败、每页 10/20/50/100、上一页/下一页，列表窗口内部滚动且表头固定，1440/390 可用且不横向溢出 |
| AC-28 | MUST | Webshare 节点健康检查默认每 24 小时，页面可选仅手动/6/12/24 小时；保存后重新预览并应用生成配置，provider 和组间隔一致；账号标题提供手动检查全部节点，返回 checked/alive/failed/duration 并刷新池视图；默认配置初始挂载后不出现 5 分钟一轮的 gstatic 全量检查 |
| AC-29 | MUST | Webshare 节点测试支持勾选节点批量测试和测试当前页，每行保留单节点测试；批量接口接收 `proxy_ids`、去重、并发 5、单批最多 100，单节点失败不中断整批，返回 summary（requested/ok/failed/duration_ms/concurrency）和逐节点结果（含错误码）；结果回填节点表并 toast 汇总 |
| AC-30 | MUST | 表格行选择统一由 `DataTable`／`ListTable` 的 `selection` 提供 44px 固定左侧列、全选/半选、行可访问名称、禁用原因和卡片模式；`TasksPage`、`WorkbenchTaskRulesTab` 和 Webshare 节点表不再手写选择列；跨筛选或跨页选择显示隐藏数 |
| AC-31 | MUST | 单节点和批量节点测试点击后立即打开结果弹窗；顶部展示实际请求（方法、URL、User-Agent、读取/连接超时），运行中显示正在测试的节点数、并发状态和待测行，完成后回填汇总（节点/可用/失败/耗时/并发/完成时间）和逐节点明细（节点、地区、HTTP 状态、可用性、延迟、出口 IP、测试时间、错误）；关闭后可从「测试结果」重新打开；弹窗打开时不重复弹 toast；1440/390/320 无横向溢出 |
| AC-32 | MUST | “检查节点”的作用范围、请求量和耗时用可见文字说明，不能只依赖 title；按钮旁提供可聚焦、可点击固定的信息图标（InfoHint），触摸屏可打开同一说明；执行前弹出二次确认并显示当前池节点数和预计请求量，确认前不发起请求。本地缓存的节点列表在服务重启后仍可直接测试，内存没有凭据时按需从 Webshare 读取并在失败时给出可重试原因，不要求用户手动“重新拉取节点” |
| AC-33 | MUST | 实例详情「面板」页签：未安装时只显示一个固定版本安装动作；安装走镜像优先＋SHA-256 校验、保留 LICENSE 与 `config.js`；`GET /api/proxies/instances/{id}/panel` 与 `/api/proxies/metacubexd/status` 不返回 controller secret；应用同源托管 `/api/proxies/instances/{id}/panel/ui/`，`config.js` 预置 controller 代理与 `localStorage` 端点，打开即连接、无需手填地址或 secret；HTTP 走 `/controller/*` 注入 secret，WebSocket 走 `/controller/{path}` 并在握手校验应用会话；每个在线实例可用，离线实例不进入切换器；`<768px` 不嵌入 iframe，显示新标签回退；learnProxy 模板 `externalUi`／`panelOrigins` 可选渲染且 `--check` 通过；1440／390／320 无页面级横向溢出 |
| AC-34 | MUST | 实例切换器只列在线实例；1280 起侧栏 sticky 在应用页眉下方并拥有独立纵向滚动，右侧详情滚动不带动侧栏；切换实例后右侧回到详情顶部；320 下选中页签自动滚入可见区域；带离线实例的旧 URL 自动回退到首个在线实例，不显示离线详情 |
| AC-35 | MUST | 实例详情「面板」页签默认打开工作区弹窗：弹窗位于页眉下方、应用导航右侧，与页眉、导航和视口边各留 16px，覆盖代理页实例列表与详情；应用导航变暗且不可操作（标准模态）；1280 下弹窗约 985×812，占主内容区 90% 以上；弹窗顶部提供在线实例切换、刷新、新标签和关闭，切换实例不关闭弹窗并重载 iframe；关闭或 Esc 回到概览并从 URL 移除 `view=panel`，焦点回到「面板」页签；`view=panel` 深链刷新自动打开；`<768px` 弹窗内保留新标签回退；1280/390/320 无页面级横向溢出 |
| AC-36 | MUST | 实例详情「请求日志」页签：仅在打开页签时通过应用 WS 代理连接 mihomo `/logs?level=<级别>`，secret 不进入浏览器；按时间、级别、来源、目标、规则、出口结构化显示，原始 payload 保留；支持 debug/info/warning/error 最低级别（切换重连并清空缓冲）、文本搜索、暂停/继续、清空、自动跟随和跳到最新；仅浏览器内存保留最近 500 条，暂停期间缓存不超过 500 条，不落盘、不建表、不进入审计正文；实例离线或流断开有明确状态和重连；窄屏表格转卡片，级别与暂停/清空收入「筛选与操作」菜单，只保留状态与搜索常驻；默认 1280 检查，本次因窄屏收纳抽查 390/320 且无页面级横向溢出 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 领域模型、发现与 mihomo 客户端 | OpenCode | `app/src/ecom_crawler/proxy/**`、`app/src/ecom_crawler/web/app.py` 的代理路由、`app/tests/test_proxy_monitor.py`、`app/schemas/openapi.json` | 任务运行/构建/规则/验证/采集执行器 | 设计确认 | AC-01～AC-03 的后端部分 | `python -m uv run --project app --extra dev --frozen python app/tests/run.py api`、`ruff check app` | 单测计数、OpenAPI 快照 | IMPLEMENTED |
| T-02 Webshare 客户端、私有设置与分组 | OpenCode | `app/src/ecom_crawler/proxy/webshare.py`、`app/src/ecom_crawler/proxy/settings.py`、`app/tests/test_proxy_webshare.py` | mihomo 控制动作、learnProxy 产物 | T-01 的模型 | AC-04、AC-05、AC-11 | 后端单测、fixture、真实只读核对 | 账号统计和分组计数 | IMPLEMENTED |
| T-03 只读 API 与代理页壳 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/frontend/src/features/proxies/**`、`app/frontend/src/app/router.tsx`、`SidebarNav.tsx`、`commands.tsx`、对应测试 | 现有工作台/任务/构建页面行为 | T-01、T-02 的接口契约 | AC-02、AC-03、AC-05、AC-12、AC-14 | 前端单测、lint/typecheck、1280/390/320 | 页面截图和 API 摘要 | IMPLEMENTED |
| T-04 原生高频控制 | OpenCode | `app/src/ecom_crawler/proxy/actions.py`、`app/src/ecom_crawler/web/app.py`、`app/frontend/src/features/proxies/**`、对应测试 | 配置生成、learnProxy 产物 | T-03 | AC-06、AC-11、AC-14 | 后端单测、controller fixture、只读拒绝 | 动作结果和审计摘要 | IMPLEMENTED |
| T-05 Webshare 实例配置生成（P2） | OpenCode | `app/src/ecom_crawler/proxy/webshare_config.py`、`service.py`、`mihomo.py`、`schemas.py`、`web/app.py` 代理路由、`app/tests/test_proxy_webshare_config.py`、`test_proxy_monitor.py`、`app/frontend/src/features/proxies/WebshareConfigPanel.tsx`、`ProxiesPage.tsx`、`lib/api.ts`、对应前端测试、`app/schemas/openapi.json`、`docs/124`、本 spec、`docs/30`、`app/README.md` | learnProxy `*.generated.yaml`、其他实例配置 | T-02 | AC-07、AC-08、AC-22～AC-25 | 配置单测、`mihomo -t`、真实端口热重载/回滚、真实出口、前端 `verify`、1280/390/320 截图 | 配置哈希、备份、审计、截图 | IMPLEMENTED |
| T-06 metacubexd 安装、应用托管与 iframe（P3） | OpenCode | `app/src/ecom_crawler/proxy/metacubexd.py`、`app/src/ecom_crawler/proxy/panel.py`、`app/src/ecom_crawler/proxy/service.py`、`app/src/ecom_crawler/web/app.py` 的面板与 controller 代理路由、`app/frontend/src/features/proxies/**`、`app/frontend/src/components/ui/Tabs.tsx`、`app/frontend/src/lib/api.ts`、`app/tests/test_proxy_metacubexd.py`、`app/pyproject.toml`、`app/uv.lock`、`scripts/check_ui_geometry.py`、`docs/120`、`app/README.md`；learnProxy 的 `templates/spider_lb.template.yaml`、`render_profile.py`、`templates/spider_lb.profiles*.json`、`tests/**`、`README.md` | 学习仓库的指纹政策；不修改外部实例配置；不暴露 secret | T-03、T-05 | AC-09、AC-10、AC-33、AC-34 | 安装 fixture、SHA 校验、面板静态/HTTP/WS 代理测试、两个实例真实走查、learnProxy 单测/`--check` | 版本/SHA、截图、几何结果、learnProxy 测试 | VERIFIED |
| T-07 验证、文档与 8765 走查 | OpenCode | 本 spec、`docs/124`、`docs/20`、`docs/37`、`docs/59`、`docs/120`（如确需）；共享文件由协调者更新 | `docs/15`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md` | T-01～T-06 | AC-13 和真实入口验证 | 全部校验命令、8765、证据落盘 | 测试计数、截图、证据路径 | IMPLEMENTED |
| T-08 v2rayN 适配（后置） | OpenCode | `app/src/ecom_crawler/proxy/provider.py`、设计文档、spec | v2rayN 实现 | v1 收口 | AC-15 | 接口单测/文档评审 | 接口文档 | PLANNED |
| T-09 实例切换、列表复用与加载性能 | OpenCode | `app/frontend/src/features/proxies/**`、`app/frontend/src/components/ui/ListTable.tsx`、`ListTable.test.tsx`、`app/frontend/src/components/ui/Tabs.tsx`、`Tabs.test.tsx`、`app/frontend/src/components/ui/LoadingState.tsx`、`LoadingState.test.tsx`、`app/frontend/src/components/ui/SplitPane.tsx`、`SplitPane.test.tsx`、`app/src/ecom_crawler/proxy/**`、`app/src/ecom_crawler/web/app.py` 代理路由、`app/tests/test_proxy_*.py`、`app/schemas/openapi.json`、`scripts/check_ui_geometry.py`、本 spec、`docs/120`、`docs/35`、`docs/30`、`docs/23`、`docs/124`、`app/README.md` | 任务运行/构建/规则/采集执行器 | T-03、T-04 | AC-12、AC-13、AC-16～AC-21 | 后端代理测试、前端 `verify`、几何脚本、1280/390/320 截图审阅 | 截图、`geometry.json`、测试计数、真实节点测试 | IMPLEMENTED |
| T-10 代理池 KPI 与节点窗口重构 | OpenCode | `app/frontend/src/features/proxies/ProxiesPage.tsx`、`ProxiesPage.test.tsx`、`WebsharePanel.tsx`、`app/frontend/src/components/ui/MetricStrip.tsx`、`MetricStrip.test.tsx`、`tablePreferences.ts`、`app/frontend/src/styles/index.css`、本 spec、`docs/124` | 代理后端语义、任务运行/构建/规则/采集执行器 | T-03、T-09 | AC-13、AC-26 | 前端 `lint`／`typecheck`／`test`／`build`、`check_ui_geometry.py --require-tables`、1440/390/320 截图审阅 | 截图、测试计数、页面高度与滚动条观察 | VERIFIED |
| T-11 有效期、请求汇总与最近请求弹窗 | OpenCode | `app/src/ecom_crawler/proxy/webshare.py`、`service.py`、`web/app.py` 代理路由、`app/tests/test_proxy_webshare.py`、`test_proxy_service.py`、`test_proxy_monitor.py`、`app/schemas/openapi.json`、`app/frontend/src/lib/api.ts`、`app/frontend/src/features/proxies/**`、本 spec、`docs/124` | 代理写动作、任务运行/构建/规则/采集执行器 | T-02、T-10 | AC-27 | 代理后端测试、OpenAPI 快照、前端验证、真实 Webshare 活动读取与 1440/390 截图 | API 字段、脱敏断言、真实请求行、截图 | VERIFIED |
| T-12 请求 KPI 与可配置健康检查 | OpenCode | `app/src/ecom_crawler/proxy/webshare_config.py`、`service.py`、`settings.py`、`schemas.py`、`web/app.py` 代理路由、`app/tests/test_proxy_webshare_config.py`、`test_proxy_settings.py`、`test_proxy_service.py`、`test_proxy_monitor.py`、`app/schemas/openapi.json`、`app/frontend/src/lib/api.ts`、`app/frontend/src/features/proxies/**`、本 spec、`docs/124` | 任务运行/构建/规则/采集执行器 | T-05、T-11 | AC-26、AC-28 | 代理后端测试、`mihomo -t` 预览/应用、真实 8765 手动检查、gstatic 请求前后采样、前端验证、1440/390/320 截图 | 配置间隔、检查结果、30 分钟活动采样、截图 | VERIFIED |
| T-13 共享表格选择列与 Webshare 批量节点测试 | OpenCode | `app/frontend/src/components/ui/DataTable.tsx`、`ListTable.tsx`、`tableSelection.tsx`、`useRowSelection.ts`、`BulkActionBar.tsx` 及对应测试、`app/frontend/src/features/tasks/TasksPage.tsx`、`app/frontend/src/features/workbench/WorkbenchTaskRulesTab.tsx`、`app/frontend/src/features/proxies/**`、`app/frontend/src/lib/api.ts`、`app/src/ecom_crawler/proxy/service.py`、`schemas.py`、`web/app.py` 代理路由、`app/tests/test_proxy_service.py`、`test_proxy_monitor.py`、`app/schemas/openapi.json`、`docs/120`、`docs/124`、本 spec | 任务运行/构建/规则/采集执行器 | T-09、T-12 | AC-29～AC-31 | 前端相关测试、代理后端测试、OpenAPI 快照、8765 真实单节点/批量测试与弹窗走查、1440/390/320 截图审阅 | 测试计数、批量结果摘要、弹窗截图 | VERIFIED |
| T-14 检查节点说明、二次确认与缓存节点测试 | OpenCode | `app/frontend/src/features/proxies/WebsharePanel.tsx`、`ProxiesPage.test.tsx`、`app/frontend/src/components/ui/InfoHint.tsx`、`app/src/ecom_crawler/proxy/service.py`、`app/tests/test_proxy_service.py`、`docs/120`、`docs/124`、本 spec | 代理后端语义、任务运行/构建/规则/采集执行器 | T-12、T-13 | AC-32 | 前端相关测试、代理服务测试、8765 信息图标/确认前无请求/确认后健康检查、服务重启后缓存节点直接测试、1440/390 截图 | 信息图标截图、确认框截图、请求计数、缓存测试结果 | VERIFIED |
| T-15 面板工作区弹窗 | OpenCode | `app/frontend/src/features/proxies/ProxyPanelDialog.tsx`、`ProxyPanel.tsx`、`ProxyInstanceDetail.tsx`、`ProxiesPage.tsx`、`ProxiesPage.test.tsx`、`ProxyPanel.test.tsx`、`ProxyPanelDialog.test.tsx`、`app/frontend/src/components/ui/Tabs.tsx`、`app/frontend/src/app/AppShell.tsx`、`app/frontend/src/styles/index.css`、`docs/120`、`docs/124`、`app/README.md`、本 spec | 面板 controller 代理、安装与 secret 注入逻辑；其他实例详情视图 | T-06 | AC-33、AC-35 | 前端代理测试、typecheck/lint/format/build、1280/390/320 几何与截图、8765 实际入口切换/关闭/焦点验证 | 测试计数、几何 JSON、截图、真实入口记录 | VERIFIED |
| T-16 实例请求日志页签 | OpenCode | `app/frontend/src/features/proxies/ProxyRequestLogs.tsx`、`ProxyRequestLogs.test.tsx`、`proxyLogs.ts`、`proxyLogs.test.ts`、`ProxyInstanceDetail.tsx`、`app/frontend/src/components/ui/DataTable.tsx`、`ListTable.tsx`、`app/frontend/vite.config.ts`、`docs/120`、`docs/124`、`app/README.md`、`scripts/check_ui_geometry.py`、本 spec | 面板安装与 controller HTTP/WS 代理逻辑；mihomo 配置写操作；其他详情视图 | T-06、T-15 | AC-36 | 前端解析/WS 组件测试、全量 `verify`、8765 真实日志流/搜索/暂停/清空/级别切换、1280 几何与 390/320 收纳抽查 | 测试计数、真实日志行、截图、几何 JSON | VERIFIED |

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

- 后端：`api` 344 项通过；`api -k Proxy` 34 项通过；`ruff check app` 通过；OpenAPI 快照已重生成。新增用例覆盖实例发现、控制器/订阅客户端、国家分组、节点健康、脱敏、路由、只读拒绝、手动实例 secret 保留、Webshare 清除 API key、离线实例 overview 跳过快照、缓存节点只刷新用量、单节点测试凭据边界、provider/配置生成、端口冲突、应用/回滚/provider 刷新和安全路径。
- 前端：100 个测试文件 635 项通过（`npm run verify`）；`lint`、`typecheck`、`design:check`、`format:check`、`build` 通过。`ProxiesPage` chunk 约 60.22 kB raw／17.74 kB gzip；主包 449.30 kB raw／139.93 kB gzip，无 500 kB 警告。
- 几何：`scripts/check_ui_geometry.py --require-tables` 在 1280x900／390x844／320x720 跑 5 个代理路径（4 个实例详情视图 + `tab=pools`），15 项通过；1280 四个详情表和代理池表均渲染，表头相对容器偏移 0、列 x／宽度对齐；390／320 无表格、无页面横向溢出。
- 8765 实际入口：页面级页签 `mihomo 实例` / `代理池` 可用；实例页发现 4 个在线实例和 1 个离线配置（spider_lb_sticky），1280 起左侧实例列表可见；代理池页不再拼接在实例页下方，只有 Webshare 供应商面板，100/100 有效，分组 all/us/eu/gb/de/fr/it/es/other 正确；API key 与出站代理保存在仓库外私有配置并只显示掩码。
- 交互：`SplitPane` 真实拖拽 240→280px、localStorage 持久化、双击还原 240px；键盘 ArrowRight/Enter 同样生效。延迟 overview／实例详情／webshare 请求后，`LoadingState` 显示旋进动画、动作和对象，不是空白等待。
- 加载性能（2026-12-07）：`overview` 首次 4.6s→2.1s、稳态 1.5s→5ms；`webshare` 首次 8.5s→3.1s、缓存命中 3ms。原因是 overview 串行取所有实例快照且离线实例每次等 controller 超时，webshare 5 个 API 串行；改为线程池并行、跳过离线实例、Webshare 独立请求并发，进程扫描只对命中的进程读 cmdline。实例详情 6ms→2ms，settings 1ms。
- 实例加载复测（2026-12-08）。在同一台 Windows 主机、4 个在线和 1 个离线实例下，离线 controller 的建连耗时由约 1.5s 降到约 0.36s，每轮 6 份 YAML 的读取次数由 18 次降到 6 次。Chromium 打开 8765 的 `/proxies` 时，冷总览请求由 1999ms 降到 579ms，首条实例详情在导航后约 811ms 返回。缓存命中时总览 9ms。代理后端测试 68 项通过，Webshare 冷加载未在本轮复测。
- Webshare 按需加载复测（2026-12-08）。同账号等价的订阅与用量读取经配置代理用时 1.64s，直连在订阅阶段约 10.15s 超时。独立冷服务实例的流量首次读取 2.82s（订阅、套餐、用量），手动刷新 1.34s（仅用量），缓存命中无上游请求。手动拉名单在临时工作区验证用时 6.08s（仅名单与名单状态），再读本地缓存约 1ms。8765 上 Chromium 的 1280、390、320px 首屏各只发一次流量请求，展开后从已有 provider 读到 100 个节点，无整页横向溢出和页面错误。前端 641 项、代理后端 71 项通过。截图位于仓库外 `workbench/webshare-loading-20261208/`。
- Webshare 缓存分层：节点列表默认复用缓存；普通读取只刷新套餐和用量（2 个请求）。用户点“重新拉取节点”才重下完整节点列表。单节点测试真实请求 `https://api.ipify.org`，实测 1.19s 返回出口 IP；结果不写回 `valid`，只写审计。
- P2 配置生成（2026-12-07）：预览 100 节点／8 组／8 端口、无冲突、`mihomo -t` 通过；应用后 `17400`–`17407` 全部监听，`WEBSHARE-ALL/US/EU/GB/DE/FR/ES/IT` 组与 provider 100 节点可见。真实出口：17401/17403/17404/17405/17406/17407 分别为 US/GB/DE/FR/ES/IT（以实际 trace 记录为准），17402 在 EU 池轮询；17401 连续新建连接返回不同 IP。provider 刷新 2.0s；回滚后仅保留旧 `17400` 入口，重新应用恢复 8 个端口。
- 代理池重构（2026-12-08）：`MetricStrip` 改为按指标数量自适应列数并支持可选进度条；代理池 KPI 固定为剩余流量、已用流量、套餐限额、请求、有效节点五项，请求卡显示总数、成功率和失败数，缺值显示 `—`，无空单元格。节点名单进入页签即读取缓存，设置和 mihomo 配置仍按展开读取。名单工具栏提供分组、每页 10/20/50/100、页码和上一页/下一页；页码与页大小写入 `node_page`／`node_size`，分组和页大小变化回到第 1 页；排序先覆盖当前分组全部节点再分页。名单窗口在桌面限高约 388px（1440×900）并在容器内滚动，`.list-scroll` 滚动条可见；页面高度由约 2265px 降到约 1209px。390 首屏 KPI 2×2 + 请求/有效节点收尾，名单窗口限高 `60dvh`，页面高度约 1890px；320 无页面横向溢出。
- 有效期与最近请求（2026-12-08）：Webshare 订阅实测 `term=monthly`、`2026-12-04 → 2027-01-03`、自动续费开启；账号标题显示本计费周期、最近请求时间和请求 KPI（实测 249,826 总请求／成功率 98.0%／4,918 失败，数据随时间变化）。真实 `GET /api/v2/proxy/activity/` 返回逐请求记录；弹窗默认最近 30 分钟，支持 1/5/10/15/30 分钟、1/6/24 小时和 6 天窗口，列表窗口内部滚动、表头固定，每页 10/20/50/100，上一页/下一页可用；实测 30 分钟约 700 条、10 分钟约 230 条、1 分钟可返回空窗口，第 2 页与上一页切换正常。目标域名、字节、耗时和错误码可见，客户端 IP、目标 IP、认证用户名和完整代理地址未返回。新增 `GET /api/proxies/webshare/activity`，`minutes` 1–129600、`limit` 1–100；无 API key 时返回 `WEBSHARE_NOT_CONFIGURED`。
- 健康检查降噪（2026-12-08）：原生成配置为 100 节点 × 每 300 秒全量 `health-check`，30 分钟 Webshare 活动里 `gstatic.com` 634/699 条（90.7%）、3.73 MB，折合约 3 万次/天、180 MB/天。设置新增 `health_check_interval`，默认 86400 秒，页面可选仅手动/6/12/24 小时；provider 与组间隔一起生成。设置 86400 与 0 均通过 `mihomo -t` 预览；应用后 live/runtime 配置均为 86400，备份 `20261208T044630888925Z`，手动检查 `WEBSHARE-ALL` 多次返回约 89–98 可用 / 2–11 失败、约 5.0s；随后 2 分钟活动窗口 11 条、gstatic 0 条，5 分钟窗口的 gstatic 仅来自手动检查突发。新增 `POST /api/proxies/webshare/healthcheck`。
- 前端测试（2026-12-08）：全套 102 个文件、649 项通过；代理页、活动弹窗、指标组件和格式化的相关用例包含在 `ProxiesPage.test.tsx`、`WebshareActivityDialog` 走查和 `MetricStrip.test.tsx`。`lint`、`typecheck`、`design:check`、`format:check`、`build` 通过。后端 `api` 359 项通过，代理过滤 94 项通过，`ruff check app` 通过；OpenAPI 快照已重生成。
- 几何与真实入口（2026-12-08）：`check_ui_geometry.py --require-tables` 在 1280x900／390x844／320x720 对用户实际 URL 和 `tab=pools` 共 6 项通过，`overflow=-15px`，1280 表格渲染、390/320 卡片；8765 实际入口打开代理池、点击「最近请求」可读取真实活动，默认 30 分钟，列表内部滚动、上一页/下一页和分钟窗口切换实测可用。
- 共享表格选择列（2026-12-08）：`DataTable`／`ListTable` 新增 `selection`，统一生成 44px 固定左侧选择列、全选/半选、行可访问名称、禁用原因和卡片模式选择；`TasksPage`、`WorkbenchTaskRulesTab` 和 Webshare 节点表完成迁移，三处手写选择列已删除。选择状态仍由 `useRowSelection` 持有，批量操作条复用 `BulkActionBar`；跨页选择显示隐藏数。
- 批量节点测试（2026-12-08）：新增 `POST /api/proxies/webshare/nodes/test`，接收 1–100 个 `proxy_ids`，去重后并发 5；单节点超时、不可达或凭据缺失只记为该节点失败，不中断整批。真实 API 测试 3 个节点 3/3 可用、2950ms；8765 勾选 2 个节点 2/2 可用（弹窗走查 1193ms）；测试当前页 20 个节点 20/20 可用、6922ms；单节点复测 1175ms 并显示 HTTP 200、出口 IP。跨页后批量条显示「其中 2 个不在当前页」。
- 测试结果弹窗（2026-12-08）：单节点和批量测试点击后立即打开，顶部显示 `GET https://api.ipify.org?format=json`、`User-Agent ecom-crawler-proxy-monitor`、读取 10s / 连接 6s，逐行显示 HTTP 状态。完成态单节点显示 1175ms、HTTP 200、出口 IP `216.173.99.163`；批量 2 节点显示 1193ms、并发 5、两行 HTTP 200 和逐行明细。关闭后账号标题「测试结果」可重新打开；弹窗打开时不重复弹 toast。390/320 弹窗转卡片，无页面横向溢出。
- 检查节点说明与确认（2026-12-08）：账号标题下常驻说明“检查节点 = 全部节点健康检查（约 100 次请求，约 5 秒，需确认）；测试选中/当前页 = 逐节点测出口 IP（首次测试会先读取节点凭据）”。按钮旁信息图标不再使用 `title`：1440 点击后显示 280px 说明浮层，390/320 触控目标为 44px，浮层不溢出。点击检查节点先打开确认框，显示当前池 100 个节点、约 100 次请求和约 5 秒；确认前 `performance` 中 healthcheck 请求为 0。
- 缓存节点测试（2026-12-08）：服务重启后内存凭据为空，`/api/proxies/webshare?nodes_only=true` 仍返回 `can_test_nodes=true`，当前页 20 个复选框和“测试当前页（20）”可用。直接测试首行节点时，后端先按需读取节点凭据，再请求 `api.ipify.org`；弹窗返回 HTTP 200、3616ms、出口 IP `216.173.99.163`，接口整体耗时 11063ms；最终重启后 API 复测 HTTP 200、1687ms，整体 4827ms，控制台 0 错误。
- 选择列、批量测试与信息图标验证：前端本次相关 6 个测试文件、111 项通过（`DataTable`、`ListTable`、`InfoHint`、`TasksPage`、`WorkbenchPage`、`ProxiesPage`）；前端 `lint`、`typecheck`、`design:check`、`build` 通过，本次修改文件 Prettier 通过（全仓 `format:check` 当前被并行新增的 `ProxyPanel.test.tsx` 阻断）。后端 `api` 379 项通过（含并行 metacubexd 用例）；本次修改的 Python 文件 `ruff check` 通过（全仓检查被并行新增 metacubexd 文件阻断，与本切片无关）；文档链接、示例和导出复核通过；OpenAPI 快照已重生成；几何脚本此前对 `/proxies` 和 `/tasks` 在 1280/390/320 共 6 项 PASS，控制台 0 错误。
- 批量测试证据：仓库外 `C:\repos\ai-ecom-crawler-evidence\workbench\proxy-batch-selection-20261208\`（勾选、批量结果、390/320 卡片和几何截图）。
- metacubexd 安装与可选原生回退（2026-12-08）：经 `gh-proxy.com` 镜像下载 `1.278.1` 的 `compressed-dist.tgz`（2,550,024 字节），SHA-256 与 GitHub Release `digest` 一致；安装 161 个文件并写入 MIT LICENSE。在 `mihomo/webshare` 的 `-d` home 创建 `metacubexd-ui` 目录链接后，生成配置写 `external-ui: ./metacubexd-ui`，预览与应用 `mihomo -t` 均通过；热重载后原生 `/ui/` 仍 404，确认 v1.19.33 只在启动时挂载，重启后 200。该路径现在只作可选回退，应用面板不依赖它，也不触发重启。
- 应用同源面板（2026-12-08）：新增 `proxy/panel.py`，以 `/api/proxies/instances/{id}/panel/ui/` 提供固定版本静态面板；`config.js` 在面板启动前写入 `window.location.origin + /controller/`、`selectedEndpoint` 和 `endpointList`，并默认浅色主题。《Clash Verge》与 `mihomo/ch` 两个不同实例切换后都直接进入 overview，不出现连接页；面板显示实时上传/下载、连接数和内存，说明 WebSocket `/traffic`、`/memory`、`/connections` 代理可用。`GET .../controller/version` 返回 `{"meta":true,"version":"v1.19.33"}`；面板写探针 `PUT /controller/proxies/__ecom_write_probe__` 到达 mihomo 并返回 404，证明同源写守卫豁免生效而非 403。
- 面板代理回归（2026-12-08）：`test_proxy_metacubexd.py` 13→19 项，覆盖 config.js 不含 secret、静态路径穿越、HTTP secret 注入、传入 token 剥离、WS URL 追加 token、面板视图 app-hosted URL 和 secret 不泄漏；`ruff check app` 通过；后端 `api` 407 项通过。前端 `Tabs` 与 `src/features/proxies` 的 3 个测试文件共 25 项通过；全量 `npm test -- --run` 104 个文件 671 项通过，`lint`／`design:check`／`format:check` 通过；本次修改文件在此前 typecheck 通过。当前全量 `typecheck`／`build` 被并行未跟踪的 `SubscriptionUsagePage.tsx` 缺失 `onAdd` 阻断，与本切片无关；本切片 8765 走查使用 16:40 已构建的 `index-DaAa5vyL.js`。锁文件新增 `websockets 15.0.1`。几何脚本对 `view=panel` 在 1280／390／320 均 PASS（`overflow=-15px`），控制台只剩面板可选的 `/api/control/info` 404 和外部 Google／GitHub 探测，已按来源过滤。
- 验收反馈回归（2026-12-08）：实例切换器只列 4 个在线实例，离线 `mihomo/spider_lb_sticky` 不再出现；带离线实例的 URL 回退到首个在线实例。1280 下侧栏在页面滚动 505px 后顶部仍为 88px，右侧详情独立滚动。320 下选中「面板」页签的 `scrollLeft=136`，页签完整可见；390／320 不再嵌入 iframe，改为明确的新标签回退。
- 面板工作区弹窗（2026-12-08）：前端全套 `npm run verify` 通过，105 个测试文件 677 项；`lint`、`typecheck`、`design:check`、`format:check`、`build` 通过，其中代理页、面板与 `Tabs` 相关 4 个文件 27 项；复跑时默认并发下有 5 个既有慢测试间歇超时，相关 6 个文件 137 项合跑通过；全仓 `format:check` 被并行新增的 `ModelHealthDetails.tsx` 阻断，本切片文件单独通过。8765 实际入口 1280×900 下弹窗位于 `(264,72)`、`985×812`，距应用导航和页眉各 16px，占主内容区 91.8%；切换 `Clash Verge → mihomo/ch` 时弹窗保持打开，iframe 换为新实例并显示累计流量/内存；关闭后 URL 移除 `view=panel`，回到概览，焦点回到「面板」页签；Esc 同样关闭。390×844 与 320×720 弹窗分别 `359×764`、`289×640`，不嵌入 iframe、显示新标签回退，页面横向溢出为 `-15px`。控制台只有面板可选的 `/api/control/info` 404 和 Google/GitHub 外部探测，无应用同源错误。几何脚本在 1280/390/320 的 `view=panel` 路径 3 项 PASS。证据在仓库外 `workbench/metacubexd-dialog-20261208/`。
- 实例请求日志（2026-12-08）：新增「请求日志」页签，直接消费 mihomo `/logs` 实时流；真实 8765 抓到 `[TCP] 127.0.0.1 → example.com:80 / qq.com:443 / baidu.com:80 / bing.com:443` 等结构化行，规则和出口列正确显示 `Match`、`RuleSet(direct_domain)`、`DIRECT` 与 `PROXY · 节点`；暂停后新行进入缓存并在继续时合并，搜索 `qq.com` 只保留匹配行，清空后缓冲归零，级别切到 debug 后重连并清空。前端全套 `npm run verify` 通过，107 个测试文件 700 项；`lint`、`typecheck`、`design:check`、`format:check`、`build` 通过；解析与 WS 组件新增 13 项。几何脚本在 1280 通过（表格），因本次窄屏收纳改动抽查 390/320（卡片、无页面级横向溢出，`-15px`），默认宽度已收为 1280。控制台 0 应用错误。证据在仓库外 `workbench/proxy-request-logs-20261208/`。
- learnProxy 模板（2026-12-08）：`spider_lb.template.yaml` 新增可选 `{{EXTERNAL_UI}}` 和 `allow-origins` 的 `{{PANEL_ORIGINS}}`；`render_profile.py` 新增 `externalUi`／`panelOrigins` 字段与校验，61 项单测通过；4 份生成物与旧模板渲染结果相比只多注释行（无 YAML 语义差异），`--check` 为“全部与模板一致”。
- 安全路径：mihomo v1.19.33 要求 file provider 和 `PUT /configs` 的配置路径位于实例 `-d` home（或 `SAFE_PATHS`）。首次把 provider 放应用数据目录时 `mihomo -t` 与 controller 均报 `path is not subpath of home directory`；改为 `<home>/webshare-provider.yaml` 和 `<home>/webshare.generated.yaml`，原 `-f` 配置同步为启动副本后通过。该约束已写入 `docs/30`。
- CI 漏网修复：旧用例用 `_webshare_at = 0.0` 表示缓存过期，在 Linux 上 `time.monotonic()` 从开机计时，CI 启动不足 TTL 时判定仍新鲜，跳过用量刷新导致断言失败。改为 `time.monotonic() - 3600` 后，在刚启动的 WSL Ubuntu + Python 3.13 环境复跑 66 个代理用例和 `api` 344 项通过；本机 Windows 同样通过。
- 真实动作：mihomo/ch 的 EU-LB 测速成功，审计 `proxy/audit.ndjson` 记录 `result=ok`；未执行真实切换节点、关闭全部连接或切 global/direct 模式，避免影响当前浏览和任务。
- 证据：仓库外 `C:\repos\ai-ecom-crawler-evidence\workbench\proxy-monitor-20261207\`（`verification.md`、`listtable/` 截图、`geometry.json`、`api-summary.json`、`audit-delay.ndjson`）。

### 视觉验收记录（visual_review）

| 场景 | 截图 | 观察 | 状态 |
| --- | --- | --- | --- |
| 1280 实例页（2026-12-08 复验） | `metacubexd-panel-20261208/1280x900-instances-online.png` | 页面级页签可见；左侧只列 4 个在线实例，离线 `mihomo/spider_lb_sticky` 不出现；列表 sticky 并有独立滚动；详情表格无横向溢出 | PASS |
| 1280 实例加载 | `listtable/loading-overview.png`、`listtable/loading-detail.png` | 实例发现和详情读取均显示旋进动画、当前动作和对象；不是空白等待 | PASS |
| 1280 池加载 | `listtable/loading-webshare.png` | 代理池加载显示「正在加载 Webshare 池」和读取范围；工具栏保留 | PASS |
| 1280 池缓存与节点测试 | `listtable/1280-pools-node-test.png`、`listtable/1280-node-tested.png` | “重新拉取节点”与普通刷新分离；每行有“测试”按钮；实测节点返回 `1306 ms` 徽标和成功提示；可用性列固定在右 | PASS |
| 1280 监听／订阅 | `listtable/1280-listeners.png`、`listtable/1280-providers.png` | 监听 12 个入口；订阅 3 个 provider，表格容器内横向滚动，操作列固定在右；页面不溢出 | PASS |
| 1280 代理池页 | `listtable/1280-pools.png` | Webshare 独立页签；无实例列表；页面高度约 2071px（不再追加在实例页后）；100/100 有效；工具栏/表格对齐 | PASS |
| 1280 显示选项 | `listtable/1280-display-options.png` | 菜单列出可隐藏列和重置列宽；实开菜单、隐藏并恢复「节点健康」列成功 | PASS |
| 1536 实例页 | `listtable/1536-instances.png` | `2xl` 恢复 controller／mixed／listener 元数据；默认宽度 280px，拖拽把手可见；页面级页签和表格正常 | PASS |
| 390 实例页／代理池 | `listtable/390-instances.png`、`listtable/390-pools.png` | 页面级页签和下拉可见；实例选择退化为下拉；代理池独立页签；无页面横向溢出 | PASS |
| 320 实例页／代理池 | `listtable/320-instances.png`、`listtable/320-pools.png` | 同 390；页签、标题和供应商徽标不裁切，无页面横向溢出 | PASS |
| 1280 mihomo 配置卡 | `listtable/1280-webshare-config-panel.png` | 已应用状态、目标实例、100 节点、8/8 分组端口、7 份备份、三条路径和四个操作按钮可见；页面无横向溢出 | PASS |
| 1280 配置预览 | `listtable/1280-webshare-config-preview.png` | 100 节点、8 个端口、`mihomo -t` 通过；8 行国家组表显示过滤、端口和节点数；应用按钮在预览后启用 | PASS |
| 1280 应用确认 | `listtable/1280-webshare-config-apply-dialog.png` | 确认框写明覆盖运行配置和 `-f` 启动配置、备份、端口中断与失败恢复；键盘可返回/确认 | PASS |
| 1280 应用结果 | `listtable/1280-webshare-config-applied-ui.png` | 提示“配置已应用并重载”；应用时间更新、备份 7、按钮恢复禁用/可用状态；真实 8 端口监听 | PASS |
| 1440 代理池 KPI 与节点窗口（2026-12-08） | `proxy-pools-redesign-20261208/1440-top.png` | KPI 固定五项、无空列；请求卡显示总数/成功率，剩余流量和有效节点带进度条；节点工具栏分页可见（每页 20、第 1/5 页）；页面高度约 1209px | PASS |
| 1440 节点窗口滚动（2026-12-08） | `proxy-pools-redesign-20261208/1440-list-scrolled.png` | 名单窗口滚动到第 5 行后表头固定，滚动条可见；分页、密度和显示选项仍在工具栏；页面无横向溢出 | PASS |
| 390 代理池（2026-12-08） | `proxy-pools-redesign-20261208/390-top.png`、`390-list.png` | KPI 2×2 + 末项通栏；名单转卡片并在限高窗口内滚动，滚动条可见；分页和分组横向滚动可用；无页面横向溢出 | PASS |
| 320 代理池（2026-12-08） | `proxy-pools-redesign-20261208/320-list.png` | 320 无横向溢出；标题、分组、分页、密度和显示选项换行后不裁切；名单窗口滚动条可见 | PASS |
| 1440 账号有效期与请求汇总（2026-12-08） | `proxy-pools-redesign-20261208/1440-activity-header.png` | 账号标题下显示本计费周期 2026-12-04 → 2027-01-03、按月计费、自动续费和最近请求时间；KPI 为五项并显示请求总数/成功率 | PASS |
| 1440 请求 KPI 与健康检查设置（2026-12-08） | `proxy-pools-redesign-20261208/1440-top.png`、`1440-settings-health.png` | KPI 五项：请求卡显示总数 249,826、成功率 98.0%、失败 4,918；设置卡健康检查为每 24 小时，提示保存后需预览并应用 | PASS |
| 1440 手动健康检查（2026-12-08） | `proxy-pools-redesign-20261208/1440-health-check-toast.png` | 点击检查节点后返回 89 可用 / 11 失败、5013ms（另一次 98/2）；随后 2 分钟窗口 11 条请求、gstatic 0 条 | PASS |
| 1440 最近请求弹窗（2026-12-08） | `proxy-pools-redesign-20261208/1440-activity-top.png` | 默认最近 30 分钟；时间窗口、仅失败、刷新、每页 10/20/50/100、上一页/下一页可用；列表窗口内部滚动（494px 可视 / 2439px 内容），表头固定；目标域名/字节/耗时/错误码可见；客户端 IP 未出现；无横向溢出 | PASS |
| 1440 最近请求滚动（2026-12-08） | `proxy-pools-redesign-20261208/1440-activity-scrolled.png` | 列表内部滚动到中段后表头仍固定，右侧滚动条可见；底部页码和上一页/下一页保持固定 | PASS |
| 1440 最近请求翻页（2026-12-08） | `proxy-pools-redesign-20261208/1440-activity-page2.png` | 从第 1 / 14 页翻到第 2 / 14 页，首行时间早于第 1 页，上一页/下一页均可用；页码和总数固定在底部 | PASS |
| 390 最近请求弹窗（2026-12-08） | `proxy-pools-redesign-20261208/390-activity-top.png` | 弹窗转卡片视图；时间窗口、仅失败、刷新同一行，每页条数和上一页/下一页不裁切；列表窗口内部滚动（430px 可视 / 8249px 内容）；无横向溢出；失败项显示中文错误原因 | PASS |
| 320 最近请求弹窗（2026-12-08） | `proxy-pools-redesign-20261208/320-activity-top.png` | 320 卡片视图；时间/筛选/刷新和分页控件换行不裁切；列表窗口内部滚动（246px 可视）；无横向溢出 | PASS |
| 390／320 配置卡 | `listtable/390-webshare-config-panel.png`、`listtable/320-webshare-config-panel.png` | 指标卡两列、路径框和按钮换行；目标实例名可读；页面无横向溢出 | PASS |
| 1440 节点选择与批量条（2026-12-08） | `proxy-batch-selection-20261208/1440-selection.png` | 44px 选择列固定在左侧，表头全选和 2 行复选框可用；批量条显示「已选 2 个节点」和「测试选中（2）」；页面无横向溢出 | PASS |
| 1440 全选当前页（2026-12-08） | `proxy-batch-selection-20261208/1440-select-all.png` | 表头全选后当前页 20 行全部勾选，批量条显示 20 个节点；点击清除后选中数回到 0 | PASS |
| 1440 单节点测试弹窗（2026-12-08） | `proxy-batch-selection-20261208/1440-test-dialog-single-request.png` | 点击后立即打开「单节点测试结果」；请求区显示 `GET https://api.ipify.org?format=json`、`User-Agent ecom-crawler-proxy-monitor`、读取 10s / 连接 6s；汇总节点 1 / 可用 1 / 失败 0 / 耗时 1175 ms；行内 HTTP 200、出口 IP 和错误「—」；无重复 toast | PASS |
| 1440 批量测试弹窗（2026-12-08） | `proxy-batch-selection-20261208/1440-test-dialog-batch-request.png` | 运行态显示「正在测试 2 个节点（并发 5）」；完成后请求区、汇总（可用 2 / 失败 0 / 耗时 1193 ms）和两行 HTTP 200 / 1191、964 ms / 出口 IP 可见；弹窗打开时无重复 toast | PASS |
| 390 测试弹窗（2026-12-08） | `proxy-batch-selection-20261208/390-test-dialog-batch-request.png` | 弹窗转卡片，请求区、汇总和 2 个节点明细可读；HTTP 状态、延迟、出口 IP 和错误不裁切；无页面横向溢出 | PASS |
| 320 测试弹窗（2026-12-08） | `proxy-batch-selection-20261208/320-test-dialog-batch-request.png` | 320 卡片弹窗，请求 URL 在请求区内横向滚动；标题、汇总和节点明细可读；列表在弹窗内滚动；无页面横向溢出 | PASS |
| 1440 检查节点信息图标（2026-12-08） | `proxy-batch-selection-20261208/1440-info-hint-open.png` | 账号标题下常驻范围和代价说明；按钮旁信息图标为真实按钮，无 `title`；点击固定 280px 说明浮层，内容含 100 节点、约 100 次请求、约 5 秒、只更新状态和执行前确认 | PASS |
| 390／320 检查节点信息图标（2026-12-08） | `proxy-batch-selection-20261208/390-info-hint-open.png`、`320-info-hint-open.png` | 触控目标 44×44px；浮层 280px 宽，390/320 视口内不溢出；常驻说明和按钮可读，页面横向滚动宽度等于视口 | PASS |
| 1440 缓存节点测试（2026-12-08） | `proxy-batch-selection-20261208/1440-cached-node-test.png` | 服务重启后内存凭据为空，节点表仍有 20 个复选框和可用的“测试当前页（20）”；直接测试首行节点成功，弹窗显示 HTTP 200、3616ms、出口 IP `216.173.99.163`，请求区字段完整 | PASS |
| 1440 检查节点二次确认（2026-12-08） | `proxy-batch-selection-20261208/1440-health-confirm.png` | 点击检查节点弹出确认框，显示当前池 100 个节点、约 100 次健康检查请求、约 5 秒、只更新可用/延迟状态；确认前未发起 healthcheck | PASS |
| 1440 检查节点结果（2026-12-08） | `proxy-batch-selection-20261208/1440-health-confirm-result.png` | 确认后仅发起 1 次 healthcheck，返回 98 可用 / 2 失败 / 5030ms；确认框关闭；当前页 20 个复选框可用 | PASS |
| 390 卡片选择（2026-12-08） | `proxy-batch-selection-20261208/390-selection-cards.png` | 卡片模式保留「全选」和行复选框，2 行已选；批量条显示 2 个节点；无页面横向溢出 | PASS |
| 320 卡片选择（2026-12-08） | `proxy-batch-selection-20261208/320-selection-cards.png` | 320 卡片模式可用；全选、行复选框、测试当前页和批量条均可见；无横向溢出 | PASS |
| 1280 运行记录选择列（2026-12-08） | `proxy-batch-selection-20261208/geometry/1280x900-tasks.png` | `TasksPage` 迁移后选择列固定左侧，表头与行复选框、列对齐正常；页面无横向溢出 | PASS |
| 1280 面板页签（2026-12-08） | `metacubexd-panel-20261208/panel-1280x900.png` | 在线实例 4 个，离线实例已隐藏；`mihomo/webshare` 面板直接进入浅色 overview，顶部显示「应用内托管 1.278.1」和「自动连接当前实例，secret 由服务端注入」；无连接页、无手动地址/密钥；切换 Clash Verge、mihomo/ch 也直接连接；无页面横向溢出 | PASS |
| 1280 侧栏 sticky（2026-12-08） | `metacubexd-panel-20261208/1280x900-sticky.png` | 页面滚动 529px 后实例列表顶部仍在 88px；右侧面板内容滚动不带动列表；列表自身可纵向滚动 | PASS |
| 390 面板页签（2026-12-08） | `metacubexd-panel-20261208/panel-390x844.png` | 实例退化为下拉；在线实例数可见；窄屏不嵌入 iframe，显示「metacubexd 面板」说明和「在新标签打开面板」，刷新/新标签按钮不裁切；无页面横向溢出 | PASS |
| 320 面板页签（2026-12-08） | `metacubexd-panel-20261208/panel-320x720.png` | 320 下当前「面板」页签自动滚入可见区（监听/连接/订阅/面板）；页面级页签不遮挡；新标签回退可操作；无页面横向溢出 | PASS |
| 1280 面板工作区弹窗（2026-12-08 二次） | `metacubexd-dialog-20261208/8765-final/1280x900-dialog.png` | 弹窗从应用导航右侧、页眉下方铺开，距两侧各 16px（985×812）；导航与实例列表被标准模态遮罩；顶部有实例切换、刷新、新标签和关闭；metacubexd 直接连接并显示累计流量、内存和流量曲线；无连接页、无手填 secret；页面横向溢出 `-15px` | PASS |
| 1280 弹窗内切换实例（2026-12-08 二次） | `metacubexd-dialog-20261208/8765-final/1280x900-dialog-switched.png` | 从弹窗顶部切到 `mihomo/ch` 后弹窗不关闭，iframe 换为新实例；累计流量和内存更新；实例下拉与其余动作不裁切 | PASS |
| 1280 关闭弹窗（2026-12-08 二次） | `metacubexd-dialog-20261208/8765-final/1280x900-dialog-closed.png` | 关闭后 URL 移除 `view=panel`，详情回到概览；焦点回到「面板」页签；没有残留遮罩或 iframe | PASS |
| 390/320 面板弹窗（2026-12-08 二次） | `metacubexd-dialog-20261208/8765-final/390x844-dialog.png`、`metacubexd-dialog-20261208/8765-final/320x720-dialog.png` | 390 弹窗 359×764、320 弹窗 289×640；不嵌入 iframe，显示新标签回退；实例切换、刷新、新标签和关闭均可见；页面横向溢出 `-15px` | PASS |
| 1280 请求日志（2026-12-08） | `proxy-request-logs-20261208/narrow-nest/1280x900-request-logs.png` | 状态「实时」与计数；结构化列为时间、级别、来源、目标、规则、出口；真实行显示 `example.com:80 Match → PROXY`、`qq.com:443 RuleSet(direct_domain) → DIRECT`；搜索/暂停/清空/级别切换可用；页面横向溢出 `-15px` | PASS |
| 390/320 请求日志收纳（2026-12-08） | `proxy-request-logs-20261208/narrow-nest/390x844-request-logs.png`、`proxy-request-logs-20261208/narrow-nest/320x720-request-logs.png` | 表格转卡片；只保留状态和搜索常驻，级别与暂停/清空进入「筛选与操作」菜单；跟随开关在页脚；页面横向溢出 `-15px` | PASS |

- 控制台：应用同源错误为 0。面板可选的 `/api/control/info` 探测返回 404，属于 metacubexd 控制中心而非应用路由；外部 Google `generate_204` 与 GitHub 版本检查不计入应用错误。两者已在 `check_ui_geometry.py` 按来源过滤并保留说明。
- 已知缺口：应用同源运行固定 SHA-256 的面板 JS，面板因此可以访问应用同源存储和 API；这是为了 universal iframe 和免手填 secret 接受的取舍，未做独立 origin 或 sandbox 隔离。局域网第二台真机仍未实测；应用面板不经 mihomo `/ui/`，但可选原生回退仍受“只在启动时挂载、需重启实例”限制。面板自身 `<768px` 布局不完整，应用改为新标签打开；真实触屏和读屏未测。其他代理池供应商只预留 `POOL_PROVIDERS` / `provider` 查询和后端适配边界，当前只有 Webshare；390／320 卡片排序仍使用 `DataTable` 内部的紧凑原生选择器（既有模式）；构建／任务列表迁移到 `ListTable` 另列后续任务；`SplitPane` 的键盘/拖拽已在 Chromium 验证，未测读屏宣布和真实触屏拖拽。真实配置应用、provider 刷新和回滚已执行，但只针对当前 Webshare 实例；其他 mihomo 实例未做破坏性写动作。
