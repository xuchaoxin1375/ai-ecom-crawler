---
title: HTTP 响应压缩保持 gzip，暂不引入 zstd
document_type: adr
status: Accepted
validation: partial
updated: 2026-12-08
---

# ADR 0048：HTTP 响应压缩保持 gzip，暂不引入 zstd

## 状态与适用范围

**Accepted（2026-12-08，保持现状；本机基准完成，未改生产代码）**。本 ADR 决定本地工作台的 HTTP 响应压缩：FastAPI／Starlette 的 `GZipMiddleware`、Vite 构建日志里的 gzip 体积报告，以及未来是否做构建期预压缩。它不决定采集请求的 `Accept-Encoding`、导出 ZIP 的压缩格式或任务结果的存储压缩。

## 背景

工作台默认 `http://127.0.0.1:8765`，README 明确不适合公网或多用户访问。当前运行时在 `app/src/ecom_crawler/web/app.py` 使用 `GZipMiddleware(minimum_size=1024, compresslevel=6)`。当前 Starlette 1.10.0 的实现默认排除 `text/event-stream`、`application/zip`、图片和字体，并对 ≥128 KiB 的块使用线程池压缩。

Vite 构建日志里的 `gzip: xx kB` 是产物体积报告，不是运行时压缩产物；项目没有接入 `.gz`／`.zst` 预压缩插件，`vite build` 输出的是未压缩的 `.js`／`.css`，由 FastAPI 按请求压缩。

浏览器端已具备 zstd 能力：[Chrome／Edge 123+、Firefox 126+](https://caniuse.com/zstd)；Safari 26.3+ 完整，26.0–26.2 部分支持。项目主要用自动更新的 Chrome／Edge，因此客户端不是主要阻碍；需要确认的是服务端中间件、回退和收益是否值得。

## 决策

- 继续使用 Starlette `GZipMiddleware`，保持 `minimum_size=1024`、`compresslevel=6`；不新增 zstd 中间件，不引入 `starlette-compress`、`zstandard` 或 `brotli` 依赖。
- 不把 Vite 构建日志中的 gzip 数字当作运行时压缩证据；不为了“让构建报告更好看”改压缩算法。构建时间主要由 TypeScript、Rollup／Vite 和插件决定，压缩报告只占很小一部分。
- 不采用 zstd-only，也不移除 gzip。未来复审通过时只采用“zstd 优先 + gzip 回退”，并保留 identity 路径。
- 如果未来目标是减小静态资源传输体积，优先评估构建期 Brotli 预压缩；如果目标是降低动态 JSON 的压缩 CPU，再评估 zstd 优先中间件。两者都需要单独测量和 ADR 更新，不在本决策内。

## 证据

2026-12-08 本机基准：Python 3.13，内存单次压缩／解压，未计 HTTP 和浏览器开销，只看量级。

| 样本 | 方案 | 压缩后 | 压缩 | 解压 |
| --- | --- | ---: | ---: | ---: |
| 当前主包 450.8 KB | gzip-6（现状） | 138.9 KB | 11.9 ms | 1.5 ms |
| 当前主包 450.8 KB | zstd-3 | 144.2 KB | 1.9 ms | 0.5 ms |
| 当前主包 450.8 KB | zstd-4（`starlette-compress` 默认） | 144.0 KB | 2.6 ms | 0.5 ms |
| 当前主包 450.8 KB | zstd-6 | 135.2 KB | 5.2 ms | 0.5 ms |
| 当前主包 450.8 KB | brotli-11（只适合构建期） | 119.2 KB | 558 ms | 1.4 ms |
| `openapi.json` 334.5 KB | gzip-6 | 18.4 KB | 2.2 ms | 0.44 ms |
| `openapi.json` 334.5 KB | zstd-4 | 21.9 KB | 0.86 ms | 0.19 ms |
| `openapi.json` 334.5 KB | zstd-6 | 17.6 KB | 1.76 ms | 0.17 ms |
| `openapi.json` 334.5 KB | brotli-5 | 16.1 KB | 2.05 ms | 0.42 ms |

- zstd 的强项是 CPU 吞吐，不是默认级别下的体积：zstd-4 在这两个样本上比 gzip-6 大 4%–19%，zstd-6 小 3%–4%。
- 主包解压只省约 1 ms；压缩耗时省约 9 ms，但发生在 Starlette 的线程池，且静态资源通常有浏览器缓存。对 localhost 单用户不可感知。
- 334.5 KB JSON 上 Brotli-5 比 gzip-6 小约 10%，压缩耗时相近；Brotli-11 体积最好但压缩 558 ms，只能构建期预压缩。两者都不是当前必须项。
- [`starlette-compress` 3.0.1](https://pypi.org/project/starlette-compress/3.0.1/) 默认会压缩 `text/event-stream`，默认允许列表不含 `text/csv` 和 `application/x-ndjson`。本应用有 SSE、CSV／NDJSON 导出，直接替换会改变流式行为和导出压缩，需要显式配置和回归。
- 2024 年有过 Chrome 与 CDN／SSL 检查组合下的 zstd 截断报告（如 [Cloudflare 社区讨论](https://community.cloudflare.com/t/zstd-compression-is-randomly-truncating-responses/701862)）；现在 Chrome 已稳定支持，但服务端链路仍应保留 gzip 回退和关闭开关。

## 备选方案

- **zstd-only 或直接移除 gzip**：客户端覆盖不足，旧 Safari、脚本和代理没有回退；拒绝。
- **zstd 优先 + gzip 回退**：技术上可行，但当前收益毫秒级，且要新增依赖、处理 SSE／NDJSON／CSV 和真实传输测量；暂缓，保留为复审后的首选运行时候选。
- **构建期 Brotli 预压缩**：静态资源体积最好，但要 Vite 插件、`.br` 文件、`Accept-Encoding` 协商和回退；对 localhost 无收益，暂缓。
- **关闭压缩**：localhost 可省一点 CPU，但会失去远程／JSON 场景的收益，且当前 gzip 已在线程池处理大块；不做。
- **只改 Vite 报告的压缩算法**：报告数字变化不影响用户传输，属于指标美化；拒绝。

## 后果

- 不新增依赖，不改变现有 SSE、导出和缓存行为，没有迁移风险。
- 静态资源和 JSON 的压缩 CPU／体积保持现状；这些差异在当前单机场景不可感知。
- 构建时间不会因为换 zstd 明显缩短；如果构建慢，应另查 TypeScript、Rollup／Vite 和插件。
- 如果后续增加局域网／远程访问，gzip 仍能工作，只是错过一部分 CPU／体积优化；届时按复审触发条件重新评估。

## 复审触发条件

- 应用改为局域网、远程或多用户访问，或出现公网部署／CDN。
- 大 JSON、NDJSON 或 CSV 导出经常走 WAN，压缩体积或 CPU 成为可测瓶颈。
- 低功耗设备上实测 gzip 压缩导致页面加载或 API 延迟明显。
- 需要构建期预压缩或静态资源体积预算，Brotli／zstd 的收益可测。
- Starlette 原生支持 zstd／Brotli，或 `starlette-compress` 等中间件进入稳定维护并被更广泛使用。
- 浏览器基线或代理链发生变化，需要重新确认 zstd 的实际协商与回退。

## 复审后的推荐实现

- 运行时：使用 `starlette-compress` 3.x 或等价中间件，zstd 优先、gzip 回退；`content_types` 排除 `text/event-stream`，把 `application/x-ndjson` 加入 `streaming_content_types`，把 `text/csv` 加入允许列表，保留 `application/zip` 等已压缩类型排除；保持 `Vary: Accept-Encoding`；验证 304、Range、identity 和 SSE 逐条到达；在 8765 做真实传输、TTFB、CPU 和页面加载对比；保留关闭 zstd 的开关，并更新本 ADR。
- 静态资源：构建期 Brotli 预压缩 `.br`，按 `Accept-Encoding` 提供，gzip／identity 回退；测量缓存命中、304 和首屏；不要把 Brotli-11 放在请求路径上。
- 不论采用哪种方案，都保留 gzip 回退，不做 zstd-only。

## 验证与回滚

- 本决策不改代码，回滚不适用。
- 已完成的验证是本机基准和浏览器支持核对；未做 8765 真实传输对比，因为没有运行时改动。
- 未来实现后必须验证 `Accept-Encoding: zstd`、`gzip`、`identity`、`Content-Encoding`、`Vary`、304、Range、SSE、CSV／NDJSON 导出和真实页面加载；失败时关闭 zstd 开关或恢复 `GZipMiddleware`。
