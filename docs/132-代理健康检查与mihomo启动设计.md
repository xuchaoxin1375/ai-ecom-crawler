---
title: 代理健康检查与 mihomo 启动设计
document_type: design
status: active
updated: 2026-12-17
---

# 代理健康检查与 mihomo 启动设计

> **设计状态（2026-12-16）**：用户确认四项决策——检查覆盖所有带代理的启动入口（含带代理构建与继续构建）、异常时阻断并引导启动、面板可启动所有有配置路径的离线实例、健康判定用 TCP 端口可连接。已按本设计实现并完成自验；项目方 2026-12-16 验收通过。
>
> 2026-12-17 增补：应用托管的 Webshare 目标实例从 `proxy/webshare/state.json` 恢复为发现候选，进程离线时仍可展示、匹配健康门禁并从面板启动；Webshare 配置目标只认状态记录的实例或 Webshare 候选，不回退到无关实例，见 [SPEC-134](specs/SPEC-134.md)。

## 问题与目标

2026-12-16 用户反馈：计算机重启后本机 mihomo 不会自动启动，依赖 `http://127.0.0.1:17211` 等 listener 端口的采集任务在恢复时直接失败；`/proxies` 页面把离线实例从切换器隐藏，也不提供启动按钮，只能手工在外部启动 mihomo 后回来点「重新发现」。

目标：

- 所有会带代理启动或恢复工作的入口，在放行前检查有效代理入口的 TCP 可达性；不可达时以 409 `PROXY_UNHEALTHY` 阻断，给出哪个地址、端口、原因，并在能匹配到离线 mihomo 实例时提供「启动 mihomo」，否则引导到 `/proxies`。
- 工作台启动预览展示有效代理与健康状态，不可达时进入阻断项，预览内即可启动匹配的离线实例后复验。
- `/proxies` 列出离线实例并提供「启动」按钮：按实例配置路径、工作目录与解析到的 mihomo 可执行文件启动后台进程，等待 controller 就绪后标记在线。
- 任何未命中实例或不可启动场景都给出可操作原因，不静默放行，也不替用户改任务代理或换分组。

## 非目标

- 不自动启动 mihomo，不做开机自启或服务化安装。
- 不提供停止、重启或结束 mihomo 进程；面板仍然只启动离线实例。
- 不做经代理的真实出网探测或节点级健康判定（用户已选 TCP 口径）；节点健康继续由代理页既有延迟测试与心跳设置负责。
- 不改变代理解析顺序、mihomo 配置生成／应用／回滚语义，不支持非回环 controller 实例的启动。
- 不检查不配置任何代理（直连）的入口，也不阻断暂停、取消、归档等停止类动作。

## 关键决策

| 决策 | 采用 | 未采用与原因 |
| --- | --- | --- |
| 健康判定 | 对有效代理 URL 的 host:port 做 1.5 秒 TCP connect；http/https 缺省 80/443，socks5 缺省 1080 | 经代理发 HTTP 请求会更慢且受上游节点、目标站波动影响，容易把运行中代理误判为不可用 |
| 有效代理 | 任务代理 → 服务默认（`serve --proxy`）→ `ECOM_FETCH_PROXY`；与 worker 实际回退顺序一致 | 只看任务字段会漏掉依赖服务默认真实口的情况；只检查任务字段也会漏掉构建默认出口 |
| 阻断语义 | 硬阻断，返回 409 `PROXY_UNHEALTHY` 与结构化 `details.proxy`；不提供确认绕过 | 不可达时放行只会产生必然失败或超时的运行，浪费预算并污染结果 |
| 命中实例 | 仅回环主机（`127.*`、`localhost`、`::1`）且端口等于实例 `mixed_port` 或任一 listener 端口；优先离线实例 | 不按任意端口猜测，避免把别的本机服务当成可启动代理 |
| 实例启动 | 后台脱离进程（Windows `DETACHED_PROCESS` + `CREATE_NEW_PROCESS_GROUP`，POSIX `start_new_session`）；日志写 `<db 目录>/proxy/logs/mihomo-<id>.log`；轮询 controller 最多 8 秒 | 附着在服务进程生命周期上会导致 App 退出即杀 mihomo；不额外引入守护进程或开机任务 |
| 二进制解析 | `MIHOMO_BIN` → 手动实例 `binary_path` → PATH（`mihomo`、`verge-mihomo` 等）→ 已知客户端安装位置 → 在线目标进程可执行文件 | 不要求用户每次都配置环境变量；已知位置覆盖本机 Clash Verge（scoop / Program Files / AppData） |
| 工作目录 | 手动实例 `home` → 本机 `mihomo.pid` 清单（learnProxy 约定）映射的 `home` → 配置所在目录 | 直接取配置父目录会让相对 `rule-providers` 路径失效，必须优先沿用既有实例工作目录 |
| 手动实例 | `ManualInstance` 新增可选 `home`、`binary_path`，旧配置缺省为空 | 不改必填字段和旧数据；需要自定义启动位置的实例显式登记 |
| 启动权限 | 沿用现有只读守卫：只读实例拒绝写操作；API 不接受远程 controller | 与代理页其他控制动作一致 |
| 错误展示 | 后端统一错误 `details.proxy`；前端 API 层识别 `PROXY_UNHEALTHY` 并派发全局事件，由全局弹窗提供「启动 mihomo」／「打开代理监控」 | 逐入口手写弹窗会漏入口且行为漂移；全局弹窗覆盖恢复、续采、复跑、构建等全部入口 |

## 机制

### 启动前代理门禁

```mermaid
sequenceDiagram
    participant UI as 前端入口
    participant A as FastAPI
    participant M as ProxyMonitor
    participant P as 代理端口
    participant D as 本机发现

    UI->>A: 恢复 / 开始 / 续采 / 复跑 / 构建等请求
    A->>A: 取有效代理（任务 → 服务默认 → 环境）
    alt 无代理
        A->>A: 直接放行原流程
    else 有代理
        A->>M: require_proxy_health(proxy_url)
        M->>P: TCP connect host:port（1.5s）
        alt 可连接
            M-->>A: ok=true
            A->>A: 继续原业务校验与状态迁移
        else 不可达
            M->>D: 按回环端口匹配缓存/发现实例
            D-->>M: 实例 id、label、status、startable、原因
            M-->>A: ok=false + 错误原因 + 实例
            A-->>UI: 409 PROXY_UNHEALTHY（details.proxy）
            UI->>UI: 全局弹窗：启动 mihomo 或打开代理监控
        end
    end
```

门禁只拦截原本会成功放行的启动动作：任务启动仅 `DRAFT`、恢复仅 `PAUSED`，幂等状态与其他非法状态仍走原状态机错误；工作台启动把代理阻断同时放进启动预览 `blockers`，接口仍独立执行同一检查，防止旧预览或直接调用绕过。检查在状态迁移和任务／构建创建之前执行，阻断不产生副作用。

覆盖入口：

| 入口 | 有效代理来源 | 说明 |
| --- | --- | --- |
| `POST /api/tasks/{id}/start`、`/resume`、`/api/tasks/bulk/control` 的恢复 | 任务 `input.proxy` → 服务默认 → 环境 | 批量恢复逐项返回 `PROXY_UNHEALTHY`，不阻断其他项 |
| `GET /api/workbench/tasks/{node_id}/start-preview` | 任务定义 `proxy` → 服务默认 → 环境 | 返回 `proxy` 健康对象；不可达加入阻断项并带 `details.proxy` |
| `POST /api/workbench/tasks/{node_id}/start` | 同上 | 接入构建与正式／样本运行都检查 |
| `PATCH /api/workbench/runs/{task_id}/config` 的 `continue` | 合并后的 `input.proxy` → 服务默认 → 环境 | 保存并继续采集 |
| `POST /api/feedback/{feedback_id}/rerun`、`/repair` | 来源运行 `input.proxy`／反馈目标 `proxy` → 服务默认 → 环境 | 复跑与规则修复构建 |
| `POST /api/builds/{id}/rebuild`、`/rewrite`、`/repair-candidate` | 目标 `proxy` → 构建记录 `proxy` → 服务默认 | 带代理的重新构建 |
| `POST /api/builds/{id}/resume`、`/continue`、`/interject`、`/api/builds/bulk/control` 的恢复 | 构建记录 `proxy` → 服务默认 | 带代理的继续构建；批量恢复逐项返回 |

### 面板启动离线实例

```mermaid
flowchart TD
    A[POST /api/proxies/instances/id/start] --> B{实例在线?}
    B -- 是 --> E1[409 PROXY_ALREADY_RUNNING]
    B -- 否 --> C{配置路径存在且可读?}
    C -- 否 --> E2[409 PROXY_CONFIG_MISSING]
    C -- 是 --> D{解析二进制 / 工作目录}
    D -- 缺失 --> E3[409 PROXY_BINARY_NOT_FOUND 或 PROXY_HOME_MISSING]
    D -- 成功 --> F[后台脱离启动 mihomo -d home -f config]
    F --> G[轮询 controller 最多 8s]
    G -- 进程提前退出或超时 --> H[清理子进程 502 PROXY_START_FAILED]
    G -- 就绪 --> I[实例标记 online、记录 pid/version/日志路径与审计]
    I --> J[返回 started + 公开实例]
```

公开实例新增 `config_path`、`home`、`startable`、`start_blocked_reason`；`start_blocked_reason` 为稳定代码（`ALREADY_ONLINE`、`CONFIG_MISSING`、`HOME_MISSING`、`BINARY_NOT_FOUND`），前端映射为可读原因。启动成功不修改磁盘配置；日志只追加，不覆盖配置文件，失败不改实例在线状态且无需回滚数据。

### 应用托管 Webshare 实例的离线恢复

应用生成并接管的 Webshare 实例，其控制器、`-f` 启动配置和 `-d` 运行目录记录在 `<db 目录>/proxy/webshare/state.json`。进程未运行时进程扫描看不到它，配置又不在常见配置目录，因此重启后需要额外从该状态恢复一个配置候选：

- 优先用 `live_config_path`，缺失时回退 `runtime_config_path`；两者都不可读则不产生候选。
- 工作目录取 `runtime_config_path` 所在目录，保证相对 `webshare-provider.yaml` 仍能解析；label 与 instance id 沿用状态记录。
- 合并时按 controller 去重：同一实例正在运行时保留进程候选，只补全缺失的配置路径、工作目录和 secret。
- Webshare 配置目标先按状态 `instance_id`、再按 controller 匹配，其次才接受名称或路径含 `webshare` 的候选；仍找不到时返回无目标，禁止拿任意实例（如 Clash Verge）充当配置目标。

恢复出的离线候选与普通配置候选走同一启动路径，因此健康门禁的 `details.proxy.instance` 能直接给出「启动 mihomo」；启动后无需修改任务代理。

### 健康检查与命中返回结构

```json
{
  "ok": false,
  "url": "http://127.0.0.1:17211",
  "host": "127.0.0.1",
  "port": 17211,
  "error": "连接被拒绝",
  "latency_ms": null,
  "instance": {
    "id": "mh-1f271ea97c",
    "label": "mihomo/spider_lb_ch",
    "status": "offline",
    "startable": true,
    "start_blocked_reason": ""
  }
}
```

`instance` 在匹配到实例时出现（在线也可出现，例如控制口在线但该端口不可达，此时文案提示检查监听配置并不可启动）。配置了代理但 URL 解析失败也按不可达阻断，不静默跳过。

### 前端交互

- `/proxies`「mihomo 实例」页签：在线实例仍在切换器；其下新增「离线实例」区，逐项显示 label、controller、配置路径与不可启动原因，可启动项提供「启动」按钮（同高 32px 档，`secondary`）。启动中禁用并显示“启动中…”，成功后刷新概览与实例详情并切换到该实例，失败用 `InlineNotice` 与 toast 同时呈现。空态文案不再说“离线实例已隐藏”。
- 工作台启动确认弹窗：新增「代理」信息块显示有效代理、健康状态与匹配实例；不可达时阻断项已列出原因，可启动时出现「启动 mihomo」按钮（启动后重新请求预览）与「代理监控」链接。
- 全局「代理不可达」弹窗：`lib/api.ts` 抛错时识别 409 `PROXY_UNHEALTHY`，派发窗口事件；`AppShell` 挂载的弹窗展示地址与原因，按 `details.proxy.instance.startable` 提供「启动 mihomo」与「打开代理监控」；启动成功后提示用户重试刚才操作。同一错误短时间内重复只更新内容，不叠加多个弹窗。
- 手动实例编辑：新增可选「工作目录」与「mihomo 可执行文件」输入，随现有 `PUT /api/proxies/manual-instances` 保存；旧数据两字段为空时回落到默认解析。

## 接口与错误

| 方法与路径 | 变化 |
| --- | --- |
| `GET /api/proxies/instances`、`GET /api/proxies/overview` | 公开实例新增 `config_path`、`home`、`startable`、`start_blocked_reason` |
| `POST /api/proxies/instances/{instance_id}/start` | 新增；返回 `{started, instance, pid, log_path}`；失败返回既有代理错误信封 |
| `GET /api/workbench/tasks/{node_id}/start-preview` | 新增 `proxy`（健康检查对象或 `null`）；不可达时 `blockers` 含 `PROXY_UNHEALTHY` |
| `GET/PUT /api/proxies/manual-instances`、`GET /api/proxies/webshare` 的实例列表 | 手动实例新增可选 `home`、`binary_path` |
| 各启动／恢复／续采／复跑／构建入口 | 代理不可达返回 409 `PROXY_UNHEALTHY`，`detail.details.proxy` 带健康对象 |

新增代理错误码：`PROXY_ALREADY_RUNNING`、`PROXY_CONFIG_MISSING`、`PROXY_HOME_MISSING`、`PROXY_BINARY_NOT_FOUND`、`PROXY_START_FAILED`；门禁错误码 `PROXY_UNHEALTHY` 走应用错误信封并复用 `details.proxy`。

## 失败与边界

- 健康检查本身异常（如无效 URL、解析失败、系统 socket 异常）一律按不可达返回并阻断，错误文案说明原因，不把异常抛成 500。
- 启动 mihomo 的子进程日志写代理目录；响应不回传日志全文或 secret，只给日志路径与失败分类。启动失败尽力结束子进程，避免残留半启动进程。
- 发现逻辑读取 `~/mihomo-sticky/*/mihomo.pid`、`~/mihomo-profiles/*/mihomo.pid` 等本机实例清单（JSON：`home`/`config`）补全离线配置候选的工作目录；读不到或格式不符时安全忽略，回落到配置父目录。清单路径只作本机线索，不写回、不改外部启动器文件。
- 不自动启动实例后重试原业务动作：启动与业务动作是两个请求，避免隐式启动掩盖权限或配置错误；前端弹窗明确提示用户重试或重新打开预览。
- 只读实例：启动路由由既有只读守卫拒绝写请求；预览与列表仍可读健康信息。
- 回退：删除启动路由与前端按钮即可恢复原只读监控；健康门禁与错误码集中在一个辅助函数与 `proxy/health.py`，可独立移除；无数据库迁移，删除后可继续使用原告警文案。

## 验证计划

- 后端单测：TCP 探测成功／拒绝／超时／无效 URL；回环端口匹配在线与离线实例、非回环不匹配；`start_instance` 成功更新状态、缺二进制／缺配置／已在线／进程提前退出／controller 超时；手动实例 `home`/`binary_path` 持久化；`mihomo.pid` 清单映射；各门禁入口 409 与放行（可连接端口）；预览 `proxy` 与阻断项；OpenAPI 快照重生成。
- 前端单测：`ProxiesPage` 离线实例展示、不可启动原因、启动成功切换与失败提示；`WorkbenchStartDialog` 代理状态与预览内启动后复验；全局 `ProxyUnhealthyDialog` 启动与跳转；手动实例表单新字段；`ApiError` 解析 `code`/`details`。
- 真实走查（8765）：`/proxies` 显示当前离线 `spider_lb_*` 实例并实际启动一个，确认控制口就绪后转为在线；用指向已启动端口的任务验证恢复／预览可放行，再用未启动端口验证阻断弹窗与「启动 mihomo」；控制台 0 错误、1280x900 无页面级横向溢出、几何脚本 PASS。
- 文档：设计、spec、规格索引、交接、`app/README.md`、文档链接与导出检查。
