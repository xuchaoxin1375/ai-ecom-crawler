---
title: 代理健康检查与 mihomo 启动
spec_id: SPEC-132
document_type: spec
status: verified
owner: OpenCode
design: ../132-代理健康检查与mihomo启动设计.md
visual_review: 8765 实际入口走查（2026-12-16）：浏览器 1704×954 查看 /proxies 离线实例列表并点击启动 mihomo/spider_lb_ch（转为在线并加载详情）、工作台暂停运行恢复被 409 拦截后的全局「代理入口不可达」弹窗；临时 8899 合成工作台任务查看启动预览的代理阻断卡与点击「启动 mihomo」后复验为可连接（临时实例已停）。check_ui_geometry.py --path /proxies PASS（1280×900，overflow=-15px，tables=0）；逐张查看 screenshot 未见重叠、裁切或页面横向溢出（离线区窄栏中文/路径换行但可读）。
updated: 2026-12-16
---

# SPEC-132：代理健康检查与 mihomo 启动

> **状态（2026-12-16，verified）**：用户已确认四项范围决策（全部带代理启动入口、硬阻断并引导启动、全部有配置路径的离线实例可启动、TCP 端口可达为健康口径），已按 [132](../132-代理健康检查与mihomo启动设计.md) 实现并完成 agent 侧自验；项目方 2026-12-16 验收通过。

## 用户结果

计算机重启后 mihomo 未自动启动时，恢复或启动依赖代理的采集／构建会在创建运行前被拦住，明确提示哪个代理端口不可达，并可在提示里直接启动匹配的离线 mihomo 实例或跳转代理监控页；`/proxies` 也能看到离线实例并一键启动，启动后控制口就绪即为在线。

## 范围与非目标

范围：

- 后端：`proxy/health.py` TCP 探测与错误文案；`ProxyMonitor` 健康检查、实例匹配、`start_instance`、公开实例启动元数据；发现层补全 `home` 与手动实例 `home`/`binary_path`；所有带代理启动入口的门禁与启动预览 `proxy` 字段；`POST /api/proxies/instances/{id}/start`；OpenAPI 快照。
- 前端：`/proxies` 离线实例列表与启动；工作台启动预览代理信息与启动按钮；全局代理不可达弹窗；手动实例可选工作目录／二进制输入；API 错误 `code`/`details` 解析。
- 衍伸面：依赖（复用 psutil、既有 `components/ui` 与 Radix Dialog，无新依赖）；启用与持久化（手动实例新字段写入现有私有配置文件，旧数据缺省为空；无数据库迁移）；停用与回退（删除新路由、门禁调用与前端按钮，无数据破坏）；失败与边界（无效 URL、缺配置、缺二进制、缺工作目录、进程早退、controller 超时、只读实例、批量逐项失败）；文档与验收（设计、spec、索引、交接、`app/README.md`、8765 走查）。

非目标：自动启动／开机自启、停止或重启 mihomo、经代理的真实出网探测、节点级健康判定、非回环 controller、修改代理配置生成与应用逻辑。

## 验收条件

- AC-01 健康门禁：所有带有效代理的启动入口（任务启动／恢复、批量恢复、工作台启动与预览、保存并继续采集、反馈复跑与修复、重新构建／重写／候选继续修复、构建恢复／继续／追问／批量恢复）在代理端口不可达时返回 409 `PROXY_UNHEALTHY`，包含地址、端口、原因与 `details.proxy`；可达时原流程正常；无代理时不检查；阻断不改变任务／构建状态。
- AC-02 启动预览：`GET /api/workbench/tasks/{node_id}/start-preview` 返回 `proxy` 健康对象；不可达时出现在 `blockers` 且 `can_start=false`；弹窗展示代理状态，可启动时可在弹窗内启动并复验。
- AC-03 面板启动：`/proxies` 展示离线实例、配置路径与不可启动原因；有配置路径且可解析二进制／工作目录的离线实例可启动，等待 controller 就绪后转为在线并可在切换器选中；启动失败给出稳定错误码与原因；只读实例不显示可执行启动动作且后端拒绝。
- AC-04 实例匹配：回环主机且端口匹配 `mixed_port` 或 listener 的离线实例随健康结果返回，可启动标记准确；非回环或未匹配端口只给通用引导；在线实例不被误判为可启动。
- AC-05 错误引导：任意入口收到 `PROXY_UNHEALTHY` 时前端弹出全局弹窗显示原因，按是否可启动提供「启动 mihomo」或「打开代理监控」。
- AC-06 手动实例与发现：手动实例可选 `home`、`binary_path` 保存／回读；本机 `mihomo.pid` 清单可把配置路径映射到工作目录；缺失或损坏清单安全忽略。
- AC-07 契约与验证：`ruff`、后端定向测试、OpenAPI 快照、前端 `verify`（含 `lint`／`typecheck`／`design:check`／`format:check`／`build`）通过；8765 实际入口走查离线实例、启动与阻断弹窗，1280x900 无页面级横向溢出，几何检查与文档检查通过。

## 任务与边界

| 任务 | 负责人 | 允许修改 | 不可修改 | 依赖 | AC | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 后端代理健康与启动 | OpenCode | `proxy/health.py`、`proxy/models.py`、`proxy/discovery.py`、`proxy/settings.py`、`proxy/service.py`、`proxy/schemas.py`、`tests/test_proxy_*.py` | 代理配置生成／应用回滚、任务状态机 | 既有代理模型与发现 | AC-01、AC-03、AC-04、AC-06 | `test_proxy_health`、`test_proxy_service`、`test_proxy_discovery`、`test_proxy_settings`、`test_proxy_monitor`、`ruff` | 见验证记录 | VERIFIED |
| T-02 后端门禁与接口 | OpenCode | `web/app.py`、`schemas/openapi.json`、`tests/test_proxy_health.py`、`tests/test_run_config.py`、`tests/test_builds.py`、`tests/run.py` | 任务／构建状态迁移语义、错误信封格式 | T-01 | AC-01、AC-02、AC-03 | 后端 `api`／`build` 分组定向、`test_feedback`、`ruff` | 见验证记录 | VERIFIED |
| T-03 前端面板与弹窗 | OpenCode | `lib/api.ts`、`features/proxies/ProxiesPage.tsx`、`features/proxies/WebsharePanel.tsx`、`features/workbench/WorkbenchStartDialogs.tsx`、`app/AppShell.tsx`、`app/ProxyUnhealthyDialog.tsx`、相关前端测试 | 既有共享组件外观、页眉收纳规则、原生控件基线 | T-02 接口契约、`docs/120` | AC-02、AC-03、AC-05 | 前端定向测试与 `npm run verify`、8765 走查、几何脚本 | 见验证记录 | VERIFIED |
| T-04 文档与验收证据 | OpenCode | `docs/132-*.md`、本 spec、`docs/specs/README.md`、`docs/README.md`、`docs/15-交接.md`、`docs/124-*.md` 增补、`app/README.md` | 业务口径文档 | T-01～T-03 | AC-07 | 文档链接、示例、导出复核、8765 验收 | 见验证记录 | VERIFIED |

## 验证记录

- 后端单测：新增 `test_proxy_health` 13 项（端点解析与拒绝、TCP 可达／超时拒绝、回环 listener 匹配离线／在线实例、可启动原因、非回环与未知端口不匹配、启动成功后在线与审计、已在线／缺配置／缺工作目录／缺二进制、进程早退、controller 超时并终止子进程、spawn 失败包装、清单映射与损坏忽略）通过；`test_run_config` 23 项（含工作台预览与启动阻断、启动路由错误信封、只读拒绝启动、恢复与批量恢复门禁、续采门禁）通过；`build` 组 204 项通过；`api` 组首轮 488 项中仅既有 6 项 `test_subscriptions` 夹具保留期失败（与本次无关）与 OpenAPI 快照差异，快照重生成后 `test_feedback` 通过；`runtime` 组 134 项通过；`ruff check app` 通过；`app/tools/export_openapi.py` 已重生成 `app/schemas/openapi.json`。
- 前端单测与构建：定向 `ProxiesPage.test.tsx`（21 项，含离线列表、启动并切换、不可启动原因、只读隐藏启动）、`WorkbenchStartDialogs.test.tsx`（5 项，含预览代理阻断与弹窗内启动复验）、`ProxyUnhealthyDialog.test.tsx`（3 项，含事件触发、启动、跳转与无实例／不可启动引导）、`AppShell.test.tsx` 通过；`npm run lint`、`npm run typecheck`、`npm run design:check`、全量 `npm test`（118 个文件 791 项）与 `npm run build` 通过（主包 464.95 kB；`ProxiesPage` 116.84 kB 懒加载 chunk）；本次改动文件 `prettier --check` 全通过。全量 `npm run verify` 仅停在 `format:check`：并行进行中的 13 个 `features/tasks/analysis/*` 与 `TaskDetailPage.test.tsx` 文件未格式化，非本次改动文件，本次未触碰。
- 8765 实际入口（重启加载新代码与构建后）：`/api/proxies/overview` 返回 4 个实例，`config_path`／`home`／`startable`／`start_blocked_reason` 齐全，`spider_lb_ch` 与 `spider_lb_robin` 通过 `mihomo.pid` 清单映射到 `mihomo-sticky/<name>` 工作目录。浏览器 `/proxies` 实测离线区显示 3 个实例；点击「启动 mihomo/spider_lb_ch」后后端实际启动 `verge-mihomo.exe -d C:\Users\opcxxu\mihomo-sticky\ch -f ...\spider_lb_ch.generated.yaml`（PID 11848），控制口 19097 与 listener 17211 均可达，经 `http://127.0.0.1:17211` 访问 `https://cp.cloudflare.com/generate_204` 返回 204；面板切到该实例在线详情并显示启动成功，浏览器控制台 0 错误。
- 8765 阻断与全局弹窗：暂停任务 `web-78d8e8aa7d71` 代理为不可达的 `http://127.0.0.1:17406`；工作台点击「继续」收到 409 `PROXY_UNHEALTHY`，显示全局「代理入口不可达」弹窗（地址、连接超时原因、未匹配实例引导、打开代理监控），任务状态保持 `PAUSED`；控制台无 JS 错误，仅有浏览器对 409 网络响应的常规记录。
- 临时 8899 合成验证（已停止，端口已释放）：带不可达代理的待接入任务启动预览显示「代理／不可达」、匹配离线实例、「启动 mihomo」与阻断项；点击后重新拉取预览显示「可连接」且「启动接入」启用。
- 几何与截图：`check_ui_geometry.py --base-url http://127.0.0.1:8765 --path /proxies` PASS（1280×900，overflow=-15px，tables=0）；证据在仓库外 `workbench/proxy-health-20261216/`：`geometry.json`、`geometry/1280x900-proxies.png`、`proxies-started-ch.png`、`proxy-unhealthy-dialog.png`、`preview-proxy-blocked.png`、`preview-proxy-healthy.png`；截图已逐张查看，离线区、弹窗和预览卡无重叠或裁切。
- 未测：`spider_lb_robin`／`spider_lb_sticky` 的真实启动（只实测启动 `spider_lb_ch`，另两个保留离线供用户按需启动）；非 Windows 平台的脱离启动与已知客户端路径（由单测包装与代码路径覆盖，未在 Linux／macOS 实机启动）；真实浏览器在 390／320 的截图（本次未涉及窄屏收纳改版，未测）。
