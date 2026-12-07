---
title: Webshare 配置采用文件 provider 与国家监听端口
document_type: adr
status: Accepted
validation: passed
updated: 2026-12-07
---

# ADR 0047：Webshare 配置采用文件 provider 与国家监听端口

## 状态与适用范围

**Accepted（2026-12-07，P2 已实现并自验，待项目方验收）**。本 ADR 决定应用接管的 Webshare mihomo 实例如何组织节点、国家组、listener 和刷新路径；不定义 Webshare API 字段、任务如何选择出口，也不改变 learnProxy 生成物的所有权。

## 背景

旧 Webshare 实例把 100 个节点全部内联在一份配置里，只有一个 `WEBSHARE-LB` 轮询组和 `17397`/`17400` 两个入口。任务无法按国家固定出口，节点刷新要重写整份配置，组和端口也随节点列表一起复制。应用已有 Webshare 池、分组和节点口令缓存，可以在不泄露凭据的前提下生成更细的出口。

同时，mihomo v1.19.33 对 file provider 和 `PUT /configs` 有安全路径限制：路径必须位于实例 `-d` home 或 `SAFE_PATHS` 内；应用数据目录默认不满足。配置生成和热重载必须按这个约束设计。

## 决策

### 文件 provider，不内联节点

- 生成 `<home>/webshare-provider.yaml`，`proxy-providers.webshare` 使用 `type: file` 和相对路径 `./webshare-provider.yaml`。
- 主配置只保留组、listener 和 provider 引用；节点口令只写在 provider 文件，权限 0600。
- 节点刷新只重写 provider，再调用 `PUT /providers/proxies/webshare`；不重写主配置、不重启实例。

### 国家/地区组 + 独立 listener

- 生成 `WEBSHARE-ALL`、`WEBSHARE-US`、`WEBSHARE-EU`、`WEBSHARE-GB`、`WEBSHARE-DE`、`WEBSHARE-FR`、`WEBSHARE-ES`、`WEBSHARE-IT` 八个 `load-balance` 组，统一 `round-robin`，`use: [webshare]`。
- 节点名由应用生成 `ws-<country>-<nnn>`，组用精确前缀或 EU 正则过滤；不依赖订阅名的模糊国家关键词。
- listener 直接 `proxy` 绑定组：`17400` all、`17401` us、`17402` eu、`17403` gb、`17404` de、`17405` fr、`17406` es、`17407` it。`17402` 在 GB/DE/FR/IT/ES 聚合池内轮询。
- `round-robin` 按新建连接轮换，不按请求；同一 keep-alive/HTTP2 连接内不换出口。

### 运行配置与 -f 启动配置分离

- controller 热重载使用 `<home>/webshare.generated.yaml`，因为它满足安全路径。
- 原进程 `-f` 指向的配置同步写入新内容，保证下次重启仍加载新配置；它只作启动副本，不作为 reload 路径。
- `proxy/webshare/` 保存生成配置副本、`state.json` 和备份；备份同时保存 `-f` 配置、运行配置和 provider。

### 应用/回滚/刷新

- 应用前预览：生成 provider + 配置、检查端口、在临时 `-d` 下跑 `mihomo -t`；预览不写 live。
- 应用：备份 → 写 provider 和生成副本 → `mihomo -t` → 写运行配置和 `-f` 配置 → `PUT /configs?force=true`；失败恢复三个文件并尝试重载旧运行配置。
- 回滚：只恢复带 live 配置且不是 provider 刷新/pre-rollback 的备份；首次应用的备份没有旧运行配置时，把旧 `-f` 内容复制到运行配置再重载。
- provider 刷新：只重写 provider 并调用 provider 刷新接口，创建不可回滚的备份，不改变组和端口。

## 备选方案

- **继续内联全部节点**：配置简单，但每次节点刷新都要重写主配置并重载，节点口令也进入主配置；拒绝。
- **单一 `WEBSHARE-LB` 组**：端口少，但无法按国家固定出口，任务只能在整池内轮询；拒绝。
- **每个节点一个 listener**：出口最细，但 100 个端口和 100 个 listener 的配置/重载成本高，且不符合按国家调度的使用方式；拒绝。
- **HTTP provider 指向 WebShare 下载 URL**：可以直接让 mihomo 拉取，但下载格式是 `host:port:user:password`，不是 mihomo provider YAML；需要额外的转换服务，且凭据在 URL/缓存中；拒绝作为默认，保留名单下载作为应用侧降级源。
- **由 learnProxy 渲染整份配置**：复用模板成熟，但应用专用命名和运行时凭据会进入 learnProxy 生成物，破坏指纹边界；拒绝。只复用 learnProxy 的 listener-per-country、`load-balance` 和 provider health-check 约定。

## 后果

- mihomo 实例重启后仍从原 `-f` 路径加载新配置；运行中的实例从 home 运行配置热重载，两条路径必须保持同步。
- 实例的 `-d` home 必须可写；没有 home 的实例只能预览，不能应用。
- provider 文件含节点口令，必须保持在实例私有 home，权限 0600；API 不返回文件内容。
- 国家组依赖应用生成的节点名前缀；如果用户手工替换 provider 文件并改节点名，过滤会失效。
- 端口固定为 17400–17407；变更端口或国家集合需要重新应用配置并热重载。
- 备份和 provider 刷新会持续增长；保留最近 10 份，provider 刷新不参与回滚。
